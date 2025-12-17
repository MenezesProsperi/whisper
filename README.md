# YouTube Audio Downloader & Transcriber 🎵

Uma aplicação web moderna para baixar áudio do YouTube e transcrever automaticamente usando Whisper AI.

## ✨ Recursos

- 🎵 Download de áudio do YouTube em MP3 de alta qualidade
- 🎤 Transcrição automática usando OpenAI Whisper
- 📊 Sistema de filas para downloads concorrentes
- 🔄 Progresso em tempo real
- 🔒 Segurança melhorada com validação de URLs
- 📱 Interface responsiva e moderna
- 🗑️ Limpeza automática de arquivos antigos (24h)
- 📈 Estatísticas do sistema

## 🚀 Instalação Rápida

### Pré-requisitos

- Python 3.8+
- ffmpeg
- CUDA (opcional, para transcrição acelerada por GPU)

### 1. Instalar ffmpeg

```bash
# Ubuntu/Debian
sudo apt install ffmpeg

# macOS
brew install ffmpeg
```

### 2. Instalar Whisper e dependências

```bash
pip3 install -r requirements.txt
```

### 3. Iniciar a aplicação

```bash
chmod +x start.sh
./start.sh
```

Acesse: http://localhost:9874

## 🎯 Uso

1. Cole a URL de um vídeo do YouTube
2. Marque a opção "Transcrever áudio" se quiser transcrição automática
3. Clique em "Baixar e Transcrever"
4. Aguarde o processamento (progresso em tempo real)
5. Baixe o áudio MP3 e/ou a transcrição

## 🏗️ Arquitetura

```
/whisper
├── app.py                 # Aplicação Flask principal
├── templates/
│   └── index.html         # Interface web
├── downloads/             # Arquivos MP3 baixados
├── transcriptions/        # Transcrições geradas
├── static/                # Arquivos estáticos (se necessário)
├── requirements.txt       # Dependências Python
├── start.sh               # Script de inicialização
└── README.md              # Documentação
```

## 🔧 Configuração

### Modelos Whisper

Edite `app.py` linha 41 para alterar o modelo:

```python
WHISPER_MODEL_SIZE = 'base'  # tiny, base, small, medium, large
```

**Tamanhos de modelo:**
- `tiny` - Mais rápido, menos preciso
- `base` - Equilíbrio (padrão)
- `small` - Boa precisão
- `medium` - Alta precisão
- `large` - Máxima precisão (requer mais RAM/VRAM)

### Limites

```python
MAX_CONCURRENT_DOWNLOADS = 3   # Downloads simultâneos
DOWNLOAD_TIMEOUT = 600          # Timeout em segundos
FILE_RETENTION_HOURS = 24       # Retenção de arquivos
```

## 🆚 Melhorias em relação ao yt-interface

### Segurança
- ✅ Validação rigorosa de URLs do YouTube
- ✅ Sanitização de nomes de arquivos
- ✅ Proteção contra path traversal
- ✅ Rate limiting implícito via fila
- ✅ Limite de tamanho de requisição

### Performance
- ✅ Sistema de filas com workers concorrentes
- ✅ Processamento assíncrono
- ✅ Limpeza automática de arquivos antigos
- ✅ Timeout configurável

### Funcionalidades
- ✅ **Transcrição automática com Whisper**
- ✅ Estatísticas em tempo real
- ✅ Suporte a múltiplos downloads simultâneos
- ✅ Interface mais moderna e responsiva
- ✅ Melhor tratamento de erros
- ✅ Logging estruturado

### Código
- ✅ Código mais organizado e documentado
- ✅ Separação de concerns
- ✅ Melhor tratamento de exceções
- ✅ Threading apropriado
- ✅ Logging profissional

## 📊 API Endpoints

### POST /api/download
Inicia um download

```json
{
  "url": "https://www.youtube.com/watch?v=...",
  "transcribe": true
}
```

### GET /api/status/<task_id>
Verifica status do download

### GET /api/download-file/<filename>
Baixa arquivo de áudio

### GET /api/download-transcript/<filename>
Baixa arquivo de transcrição

### GET /api/stats
Estatísticas do sistema

## 🐛 Troubleshooting

### Erro: "Whisper não encontrado"
```bash
pip3 install openai-whisper
```

### Erro: "ffmpeg não encontrado"
```bash
sudo apt install ffmpeg
```

### Erro: "CUDA out of memory"
Use um modelo menor ou force CPU:
```python
# Em app.py, adicione:
result = model.transcribe(str(audio_path), fp16=False)
```

## 📝 Licença

MIT License

## 🤝 Contribuições

Contribuições são bem-vindas! Sinta-se à vontade para abrir issues ou pull requests.

## 👨‍💻 Autor

Versão melhorada criada com Claude Code
Baseado no projeto yt-interface original
