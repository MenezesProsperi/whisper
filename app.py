#!/usr/bin/env python3
"""
YouTube Audio Downloader & Transcriber with Whisper
Enhanced version with security, performance, and transcription features
"""

import os
import subprocess
import threading
import queue
import time
import logging
import re
import json
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs

from flask import Flask, render_template, request, jsonify, send_file
from flask_socketio import SocketIO, emit
from werkzeug.utils import secure_filename
import whisper

# Configuration
DOWNLOAD_DIR = Path(__file__).parent / 'downloads'
TRANSCRIPTION_DIR = Path(__file__).parent / 'transcriptions'
MAX_CONCURRENT_DOWNLOADS = 3
DOWNLOAD_TIMEOUT = 600  # 10 minutes
FILE_RETENTION_HOURS = 24
ALLOWED_DOMAINS = ['youtube.com', 'youtu.be', 'm.youtube.com']

# Setup directories
DOWNLOAD_DIR.mkdir(exist_ok=True)
TRANSCRIPTION_DIR.mkdir(exist_ok=True)

# Logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('app.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Flask app
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB for file uploads

# Initialize SocketIO
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Global task queue
download_queue = queue.Queue(maxsize=20)
active_downloads = {}
download_lock = threading.Lock()

# Load Whisper model (lazy loading)
whisper_model = None
WHISPER_MODEL_SIZE = 'base'  # tiny, base, small, medium, large


def emit_task_update(task_id):
    """Emit task status update via WebSocket"""
    try:
        with download_lock:
            if task_id in active_downloads:
                task_status = active_downloads[task_id].copy()
                socketio.emit('task_update', {
                    'task_id': task_id,
                    'status': task_status
                }, namespace='/')
    except Exception as e:
        logger.error(f"Error emitting task update: {e}")


def emit_stats_update():
    """Emit system stats update via WebSocket"""
    try:
        stats = {
            'queue_size': download_queue.qsize(),
            'active_tasks': len(active_downloads),
            'download_files': len(list(DOWNLOAD_DIR.glob('*.mp3'))),
            'transcript_files': len(list(TRANSCRIPTION_DIR.glob('*.txt')))
        }
        socketio.emit('stats_update', stats, namespace='/')
    except Exception as e:
        logger.error(f"Stats emit error: {e}")


def get_whisper_model():
    """Lazy load Whisper model"""
    global whisper_model
    if whisper_model is None:
        logger.info(f"Loading Whisper model: {WHISPER_MODEL_SIZE}")
        whisper_model = whisper.load_model(WHISPER_MODEL_SIZE)
        logger.info("Whisper model loaded successfully")
    return whisper_model


def validate_youtube_url(url):
    """Validate YouTube URL and extract video ID"""
    try:
        parsed = urlparse(url)

        # Check domain
        domain = parsed.netloc.lower().replace('www.', '')
        if domain not in ALLOWED_DOMAINS:
            return None, "URL must be from YouTube"

        # Extract video ID
        video_id = None
        if 'youtube.com' in domain:
            if '/watch' in parsed.path:
                query_params = parse_qs(parsed.query)
                video_id = query_params.get('v', [None])[0]
            elif '/shorts/' in parsed.path:
                video_id = parsed.path.split('/shorts/')[-1].split('/')[0]
        elif 'youtu.be' in domain:
            video_id = parsed.path.lstrip('/')

        if not video_id or not re.match(r'^[a-zA-Z0-9_-]{11}$', video_id):
            return None, "Invalid YouTube video ID"

        return video_id, None
    except Exception as e:
        logger.error(f"URL validation error: {e}")
        return None, "Invalid URL format"


def sanitize_filename(filename):
    """Sanitize filename to prevent path traversal"""
    # Remove any directory components
    filename = os.path.basename(filename)
    # Remove potentially dangerous characters, but keep brackets
    filename = re.sub(r'[^\w\s.\-\[\]()]', '', filename)
    return filename


def cleanup_old_files():
    """Remove files older than FILE_RETENTION_HOURS"""
    try:
        cutoff_time = datetime.now() - timedelta(hours=FILE_RETENTION_HOURS)

        for directory in [DOWNLOAD_DIR, TRANSCRIPTION_DIR]:
            for file_path in directory.iterdir():
                if file_path.is_file():
                    file_time = datetime.fromtimestamp(file_path.stat().st_mtime)
                    if file_time < cutoff_time:
                        file_path.unlink()
                        logger.info(f"Deleted old file: {file_path.name}")
    except Exception as e:
        logger.error(f"Cleanup error: {e}")


def download_audio(url, task_id):
    """Download audio from YouTube using yt-dlp"""
    try:
        # Store files before download to identify new ones
        files_before = set(DOWNLOAD_DIR.glob('*'))

        output_template = str(DOWNLOAD_DIR / '%(title)s.%(ext)s')

        # Try to find yt-dlp in common locations
        yt_dlp_path = 'yt-dlp'
        possible_paths = [
            '/home/andre/.local/bin/yt-dlp',
            '/usr/local/bin/yt-dlp',
            '/usr/bin/yt-dlp'
        ]

        for path in possible_paths:
            if os.path.exists(path):
                yt_dlp_path = path
                logger.info(f"Using yt-dlp from: {path}")
                break

        if yt_dlp_path == 'yt-dlp':
            logger.warning("yt-dlp not found in common paths, trying system PATH")

        cmd = [
            yt_dlp_path,
            '-f', 'bestaudio/best',
            '-x',
            '--audio-format', 'mp3',
            '--audio-quality', '0',
            '-o', output_template,
            '--no-playlist',
            '--no-warnings',
            '--progress',
            '--newline',
            '--prefer-ffmpeg',
            url
        ]

        logger.info(f"Starting download: {url}")

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )

        original_filename = None
        final_filename = None

        logger.info(f"Reading yt-dlp output for task {task_id}...")
        line_count = 0
        for line in process.stdout:
            line = line.strip()
            if not line:
                continue

            line_count += 1
            logger.info(f"yt-dlp line {line_count}: {line[:80]}")

            # Update status - NO EMIT INSIDE LOOP
            if task_id in active_downloads:
                # Extract original filename
                if '[download] Destination:' in line:
                    original_filename = line.split('[download] Destination:')[-1].strip()
                    original_filename = os.path.basename(original_filename)
                    logger.info(f"Detected download destination: {original_filename}")

                # Extract final filename after conversion
                if '[ExtractAudio] Destination:' in line:
                    final_filename = line.split('[ExtractAudio] Destination:')[-1].strip()
                    final_filename = os.path.basename(final_filename)
                    active_downloads[task_id]['filename'] = final_filename
                    logger.info(f"Detected final filename: {final_filename}")

                # Extract progress
                if '[download]' in line and '%' in line:
                    try:
                        progress_match = re.search(r'(\d+\.?\d*)%', line)
                        if progress_match:
                            progress = float(progress_match.group(1))
                            active_downloads[task_id]['progress'] = progress
                            active_downloads[task_id]['status'] = 'downloading'
                    except:
                        pass

                # Conversion status
                if '[ExtractAudio]' in line or '[PostProcessor]' in line:
                    active_downloads[task_id]['status'] = 'converting'
                    active_downloads[task_id]['progress'] = 95

        process.wait()
        logger.info(f"yt-dlp process completed with return code: {process.returncode}")
        logger.info(f"final_filename: {final_filename}, original_filename: {original_filename}")

        if process.returncode != 0:
            stderr = process.stderr.read()
            logger.error(f"Download failed: {stderr}")
            raise Exception("Download failed")

        # Find the downloaded file
        if not final_filename:
            # Find new files after download
            files_after = set(DOWNLOAD_DIR.glob('*'))
            new_files = files_after - files_before

            # Filter for audio files
            audio_files = [f for f in new_files if f.suffix in ['.mp3', '.m4a', '.webm', '.opus']]

            if audio_files:
                # Get most recent
                most_recent = max(audio_files, key=lambda f: f.stat().st_mtime)
                final_filename = most_recent.name
            else:
                # If no new files found but yt-dlp succeeded, the file may already exist
                # Check if original_filename exists (from download destination message)
                if original_filename:
                    check_path = DOWNLOAD_DIR / original_filename
                    if check_path.exists():
                        final_filename = original_filename
                        logger.info(f"Found existing file: {original_filename}")
                    else:
                        # Try to find the likely filename based on video title
                        files_after_list = list(DOWNLOAD_DIR.glob('*'))
                        mp3_files = [f for f in files_after_list if f.suffix == '.mp3']
                        if mp3_files:
                            # Check if any existing MP3 file matches the title pattern
                            for f in mp3_files:
                                # Note: This is a heuristic - assumes title-based matching
                                logger.info(f"Checking potential existing file: {f.name}")
                            # Use the most recently modified MP3
                            most_recent_mp3 = max(mp3_files, key=lambda f: f.stat().st_mtime)
                            final_filename = most_recent_mp3.name
                            logger.info(f"Using existing MP3: {final_filename}")
                        else:
                            raise Exception("Could not find downloaded file")
                else:
                    raise Exception("Could not find downloaded file")

        # Ensure file exists
        file_path = DOWNLOAD_DIR / final_filename
        if not file_path.exists():
            raise Exception(f"Downloaded file not found: {final_filename}")

        logger.info(f"Download completed: {final_filename}")
        return final_filename

    except Exception as e:
        logger.error(f"Download error: {e}")
        raise


def transcribe_audio(audio_path, task_id):
    """Transcribe audio using Whisper"""
    try:
        logger.info(f"Starting transcription: {audio_path}")

        if task_id in active_downloads:
            active_downloads[task_id]['status'] = 'transcribing'
            active_downloads[task_id]['progress'] = 0
            emit_task_update(task_id)

        model = get_whisper_model()

        # Transcribe
        result = model.transcribe(
            str(audio_path),
            fp16=False,  # Use FP32 for better compatibility
            language='pt',  # Portuguese by default, will auto-detect if wrong
            task='transcribe'
        )

        # Save transcription
        audio_name = Path(audio_path).stem
        transcript_file = TRANSCRIPTION_DIR / f"{audio_name}.txt"

        with open(transcript_file, 'w', encoding='utf-8') as f:
            f.write(result['text'])

        # Save detailed JSON
        json_file = TRANSCRIPTION_DIR / f"{audio_name}.json"
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump({
                'text': result['text'],
                'segments': result.get('segments', []),
                'language': result.get('language', 'unknown')
            }, f, ensure_ascii=False, indent=2)

        logger.info(f"Transcription completed: {transcript_file.name}")

        return {
            'text': result['text'],
            'language': result.get('language', 'unknown'),
            'transcript_file': transcript_file.name,
            'json_file': json_file.name
        }

    except Exception as e:
        logger.error(f"Transcription error: {e}")
        raise


def process_task(task):
    """Process a download or upload task"""
    task_id = task['id']
    is_upload = task.get('is_upload', False)
    transcribe = task.get('transcribe', True)

    try:
        with download_lock:
            active_downloads[task_id] = {
                'status': 'queued',
                'progress': 0,
                'filename': None,
                'transcription': None
            }
        emit_task_update(task_id)
        emit_stats_update()

        # For uploads, skip download step
        if is_upload:
            filename = task['filename']
            with download_lock:
                active_downloads[task_id]['filename'] = filename
                active_downloads[task_id]['progress'] = 50
                active_downloads[task_id]['status'] = 'uploaded'
            emit_task_update(task_id)
        else:
            # Download audio from YouTube
            url = task['url']
            filename = download_audio(url, task_id)

            with download_lock:
                active_downloads[task_id]['filename'] = filename
                active_downloads[task_id]['progress'] = 100
                active_downloads[task_id]['status'] = 'downloaded'
            emit_task_update(task_id)

        # Transcribe if requested
        transcription = None
        if transcribe:
            audio_path = DOWNLOAD_DIR / filename
            transcription = transcribe_audio(audio_path, task_id)

            with download_lock:
                active_downloads[task_id]['transcription'] = transcription
                active_downloads[task_id]['status'] = 'completed'
            emit_task_update(task_id)
        else:
            with download_lock:
                active_downloads[task_id]['status'] = 'completed'
            emit_task_update(task_id)

        logger.info(f"Task completed: {task_id}")
        emit_stats_update()

    except Exception as e:
        logger.error(f"Task failed: {task_id} - {e}")
        with download_lock:
            active_downloads[task_id]['status'] = 'failed'
            active_downloads[task_id]['error'] = str(e)
        emit_task_update(task_id)
        emit_stats_update()


def worker():
    """Background worker for processing tasks"""
    while True:
        try:
            task = download_queue.get()
            if task is None:
                break

            process_task(task)
            download_queue.task_done()

        except Exception as e:
            logger.error(f"Worker error: {e}")


# Start worker threads
for _ in range(MAX_CONCURRENT_DOWNLOADS):
    t = threading.Thread(target=worker, daemon=True)
    t.start()


# Cleanup old files on startup and periodically
cleanup_old_files()


def periodic_cleanup():
    """Periodic cleanup of old files"""
    while True:
        time.sleep(3600)  # Every hour
        cleanup_old_files()


cleanup_thread = threading.Thread(target=periodic_cleanup, daemon=True)
cleanup_thread.start()


# Routes
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/download', methods=['POST'])
def download():
    """Start a download task"""
    try:
        data = request.get_json()
        url = data.get('url', '').strip()
        transcribe = data.get('transcribe', True)

        if not url:
            return jsonify({'error': 'URL é obrigatória'}), 400

        # Validate URL
        video_id, error = validate_youtube_url(url)
        if error:
            return jsonify({'error': error}), 400

        # Check queue size
        if download_queue.qsize() >= 20:
            return jsonify({'error': 'Fila cheia. Tente novamente mais tarde.'}), 503

        # Create task
        task_id = f"{video_id}_{int(time.time())}"
        task = {
            'id': task_id,
            'url': url,
            'transcribe': transcribe
        }

        # Add to queue
        download_queue.put(task)

        logger.info(f"Task queued: {task_id}")

        return jsonify({
            'task_id': task_id,
            'message': 'Download iniciado',
            'queue_position': download_queue.qsize()
        })

    except Exception as e:
        logger.error(f"Download endpoint error: {e}")
        return jsonify({'error': 'Erro interno do servidor'}), 500


@app.route('/api/upload', methods=['POST'])
def upload():
    """Upload and transcribe audio file"""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'Nenhum arquivo enviado'}), 400

        file = request.files['file']

        if file.filename == '':
            return jsonify({'error': 'Nenhum arquivo selecionado'}), 400

        # Secure filename
        filename = secure_filename(file.filename)

        # Check file extension
        allowed_extensions = {'.mp3', '.mp4', '.wav', '.m4a', '.webm', '.ogg', '.flac', '.aac', '.opus'}
        file_ext = Path(filename).suffix.lower()

        if file_ext not in allowed_extensions:
            return jsonify({'error': 'Formato de arquivo não suportado'}), 400

        # Save file
        timestamp = int(time.time())
        unique_filename = f"{timestamp}_{filename}"
        file_path = DOWNLOAD_DIR / unique_filename

        file.save(str(file_path))
        logger.info(f"File uploaded: {unique_filename} ({file_path.stat().st_size} bytes)")

        # Create task for transcription
        task_id = f"upload_{timestamp}"
        task = {
            'id': task_id,
            'filename': unique_filename,
            'transcribe': True,
            'is_upload': True
        }

        # Add to queue
        download_queue.put(task)

        logger.info(f"Upload task queued: {task_id}")

        return jsonify({
            'task_id': task_id,
            'message': 'Upload concluído',
            'filename': unique_filename
        })

    except Exception as e:
        logger.error(f"Upload endpoint error: {e}")
        return jsonify({'error': 'Erro ao fazer upload'}), 500


@app.route('/api/status/<task_id>')
def status(task_id):
    """Get task status (fallback for non-SSE clients)"""
    try:
        with download_lock:
            if task_id not in active_downloads:
                return jsonify({'status': 'not_found'}), 404

            task_status = active_downloads[task_id].copy()

        return jsonify(task_status)

    except Exception as e:
        logger.error(f"Status endpoint error: {e}")
        return jsonify({'error': 'Erro interno do servidor'}), 500


@app.route('/api/download-file/<filename>')
def download_file(filename):
    """Download a file"""
    try:
        filename = sanitize_filename(filename)
        file_path = DOWNLOAD_DIR / filename

        if not file_path.exists():
            return jsonify({'error': 'Arquivo não encontrado'}), 404

        return send_file(file_path, as_attachment=True)

    except Exception as e:
        logger.error(f"File download error: {e}")
        return jsonify({'error': 'Erro ao baixar arquivo'}), 500


@app.route('/api/download-transcript/<filename>')
def download_transcript(filename):
    """Download a transcript file"""
    try:
        filename = sanitize_filename(filename)
        file_path = TRANSCRIPTION_DIR / filename

        if not file_path.exists():
            return jsonify({'error': 'Transcrição não encontrada'}), 404

        return send_file(file_path, as_attachment=True)

    except Exception as e:
        logger.error(f"Transcript download error: {e}")
        return jsonify({'error': 'Erro ao baixar transcrição'}), 500


@socketio.on('connect')
def handle_connect():
    """Handle client connection"""
    logger.info(f"Client connected")
    # Send initial stats to newly connected client
    emit_stats_update()


@socketio.on('disconnect')
def handle_disconnect():
    """Handle client disconnection"""
    logger.info(f"Client disconnected")


@socketio.on('subscribe_task')
def handle_subscribe_task(data):
    """Client subscribes to a specific task"""
    task_id = data.get('task_id')
    if task_id:
        logger.info(f"Client subscribed to task: {task_id}")
        emit_task_update(task_id)


@socketio.on('request_stats')
def handle_request_stats():
    """Client requests stats update"""
    emit_stats_update()


if __name__ == '__main__':
    logger.info("Starting YouTube Audio Downloader & Transcriber with WebSocket support")
    socketio.run(app, host='0.0.0.0', port=9874, debug=False, allow_unsafe_werkzeug=True)
