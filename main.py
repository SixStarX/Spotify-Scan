import os
import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from mutagen.easyid3 import EasyID3
from mutagen.mp3 import MP3
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from datetime import datetime
import threading
import time

# ===== CONFIGURAÇÃO SPOTIFY =====
CLIENT_ID = "SEU_CLIENT_ID"
CLIENT_SECRET = "SEU_CLIENT_SECRET"
REDIRECT_URI = "http://localhost:8888/callback"
SCOPE = "playlist-modify-public playlist-modify-private"

# Arquivo de fila offline
QUEUE_FILE = "spotify_queue.json"

class SpotifyPlaylistManager:
    def __init__(self):
        self.sp = None
        self.api_online = False
        self.queue = self.carregar_fila()
        
    def inicializar_spotify(self):
        """Tenta conectar com a API do Spotify"""
        try:
            self.sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
                client_id=CLIENT_ID,
                client_secret=CLIENT_SECRET,
                redirect_uri=REDIRECT_URI,
                scope=SCOPE,
                requests_timeout=5
            ))
            # Testa a conexão
            self.sp.current_user()
            self.api_online = True
            return True
        except Exception as e:
            print(f"API Offline: {e}")
            self.api_online = False
            return False
    
    def carregar_fila(self):
        """Carrega fila de sincronização pendente"""
        if os.path.exists(QUEUE_FILE):
            with open(QUEUE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []
    
    def salvar_fila(self):
        """Salva fila no disco"""
        with open(QUEUE_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.queue, f, indent=2, ensure_ascii=False)
    
    def obter_musicas(self, pasta):
        """Extrai metadados dos MP3s"""
        arquivos = sorted(os.listdir(pasta))
        musicas = []

        for arquivo in arquivos:
            if arquivo.lower().endswith(".mp3"):
                caminho = os.path.join(pasta, arquivo)
                try:
                    audio = EasyID3(caminho)
                    titulo = audio.get("title", [None])[0]
                    artista = audio.get("artist", [None])[0]
                    album = audio.get("album", [None])[0]
                except:
                    titulo = os.path.splitext(arquivo)[0]
                    artista = None
                    album = None

                musicas.append({
                    "titulo": titulo or arquivo,
                    "artista": artista,
                    "album": album,
                    "arquivo": arquivo
                })

        return musicas
    
    def buscar_musica(self, musica):
        """Busca música no Spotify"""
        if not self.api_online:
            return None
            
        try:
            if musica["titulo"] and musica["artista"]:
                query = f'track:{musica["titulo"]} artist:{musica["artista"]}'
            else:
                query = musica["titulo"]

            resultados = self.sp.search(q=query, type="track", limit=1)

            if resultados["tracks"]["items"]:
                return resultados["tracks"]["items"][0]["uri"]
        except:
            self.api_online = False
            
        return None
    
    def adicionar_a_fila(self, playlist_id, musicas):
        """Adiciona requisição à fila offline"""
        item = {
            "playlist_id": playlist_id,
            "musicas": musicas,
            "data_criacao": datetime.now().isoformat(),
            "tentativas": 0
        }
        self.queue.append(item)
        self.salvar_fila()
    
    def processar_fila(self, callback=None):
        """Processa itens pendentes na fila"""
        if not self.api_online:
            if not self.inicializar_spotify():
                return False, "API ainda offline"
        
        processados = 0
        erros = []
        
        for item in self.queue[:]:  # Cópia da lista
            try:
                playlist_id = item["playlist_id"]
                musicas = item["musicas"]
                
                uris = []
                for musica in musicas:
                    uri = self.buscar_musica(musica)
                    if uri:
                        uris.append(uri)
                
                if uris:
                    self.sp.playlist_add_items(playlist_id, uris)
                    self.queue.remove(item)
                    processados += 1
                    if callback:
                        callback(f"✓ Processado: {len(uris)} músicas")
                        
            except Exception as e:
                item["tentativas"] += 1
                erros.append(str(e))
                if item["tentativas"] >= 3:
                    self.queue.remove(item)
        
        self.salvar_fila()
        return True, f"{processados} itens sincronizados"
    
    def exportar_para_txt(self, musicas, playlist_url):
        """Exporta lista de músicas para arquivo texto"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"spotify_export_{timestamp}.txt"
        
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(f"Playlist: {playlist_url}\n")
            f.write(f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n")
            f.write("="*50 + "\n\n")
            
            for i, musica in enumerate(musicas, 1):
                f.write(f"{i}. {musica['titulo']}")
                if musica['artista']:
                    f.write(f" - {musica['artista']}")
                if musica['album']:
                    f.write(f" [{musica['album']}]")
                f.write("\n")
        
        return filename

# ===== INTERFACE =====

class SpotifyApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Spotify Playlist Automator (Offline-Ready)")
        self.root.geometry("600x450")
        
        self.manager = SpotifyPlaylistManager()
        self.pasta_var = tk.StringVar()
        self.playlist_var = tk.StringVar()
        
        self.criar_interface()
        self.verificar_status_api()
        self.verificar_fila_pendente()
        
    def criar_interface(self):
        # Status da API
        self.status_frame = tk.Frame(self.root)
        self.status_frame.pack(pady=10)
        
        self.status_label = tk.Label(
            self.status_frame, 
            text="⚠ Verificando API...", 
            font=("Arial", 10, "bold")
        )
        self.status_label.pack()
        
        # Fila pendente
        self.queue_label = tk.Label(self.root, text="", fg="orange")
        self.queue_label.pack()
        
        # Seleção de pasta
        tk.Label(self.root, text="Pasta de músicas").pack(pady=(10,0))
        tk.Entry(self.root, textvariable=self.pasta_var, width=60).pack()
        tk.Button(
            self.root, 
            text="📁 Selecionar Pasta", 
            command=self.selecionar_pasta
        ).pack(pady=5)
        
        # Playlist URL
        tk.Label(self.root, text="Link da Playlist Spotify").pack()
        tk.Entry(self.root, textvariable=self.playlist_var, width=60).pack()
        
        # Botões de ação
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(pady=20)
        
        tk.Button(
            btn_frame, 
            text="🎵 Adicionar à Playlist", 
            command=self.adicionar_playlist,
            bg="#1DB954",
            fg="white",
            font=("Arial", 10, "bold"),
            width=20
        ).pack(side=tk.LEFT, padx=5)
        
        tk.Button(
            btn_frame, 
            text="💾 Exportar TXT", 
            command=self.exportar_txt,
            width=15
        ).pack(side=tk.LEFT, padx=5)
        
        # Botão sincronizar fila
        self.btn_sync = tk.Button(
            self.root,
            text="🔄 Sincronizar Fila Pendente",
            command=self.sincronizar_fila,
            state=tk.DISABLED
        )
        self.btn_sync.pack(pady=5)
        
        # Log
        tk.Label(self.root, text="Log de atividades:").pack()
        self.log_text = tk.Text(self.root, height=8, width=70)
        self.log_text.pack(pady=5)
        
    def log(self, mensagem):
        """Adiciona mensagem ao log"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {mensagem}\n")
        self.log_text.see(tk.END)
        
    def verificar_status_api(self):
        """Verifica status da API em thread separada"""
        def check():
            if self.manager.inicializar_spotify():
                self.status_label.config(
                    text="✓ API Online", 
                    fg="green"
                )
                self.log("Conectado à API do Spotify")
            else:
                self.status_label.config(
                    text="✗ API Offline - Modo Fila Ativado", 
                    fg="red"
                )
                self.log("API offline. Músicas serão adicionadas à fila.")
        
        threading.Thread(target=check, daemon=True).start()
        
    def verificar_fila_pendente(self):
        """Verifica se há itens na fila"""
        if len(self.manager.queue) > 0:
            self.queue_label.config(
                text=f"⚠ {len(self.manager.queue)} sincronização(ões) pendente(s)"
            )
            self.btn_sync.config(state=tk.NORMAL)
            
    def selecionar_pasta(self):
        pasta = filedialog.askdirectory()
        self.pasta_var.set(pasta)
        
    def adicionar_playlist(self):
        pasta = self.pasta_var.get()
        playlist_url = self.playlist_var.get()

        if not pasta or not playlist_url:
            messagebox.showerror("Erro", "Selecione a pasta e a playlist.")
            return

        playlist_id = playlist_url.split("/")[-1].split("?")[0]
        
        self.log("Analisando arquivos MP3...")
        musicas = self.manager.obter_musicas(pasta)
        self.log(f"Encontradas {len(musicas)} músicas")
        
        if self.manager.api_online:
            # Modo online - adiciona diretamente
            self.log("Buscando músicas no Spotify...")
            uris = []
            
            for i, musica in enumerate(musicas, 1):
                uri = self.manager.buscar_musica(musica)
                if uri:
                    uris.append(uri)
                self.log(f"Processando {i}/{len(musicas)}: {musica['titulo']}")

            if uris:
                try:
                    self.manager.sp.playlist_add_items(playlist_id, uris)
                    messagebox.showinfo(
                        "Sucesso", 
                        f"✓ {len(uris)} músicas adicionadas à playlist!"
                    )
                    self.log(f"✓ Sincronização concluída: {len(uris)} músicas")
                except:
                    # Se falhar, adiciona à fila
                    self.manager.adicionar_a_fila(playlist_id, musicas)
                    self.log("⚠ Erro ao sincronizar. Adicionado à fila.")
                    self.verificar_fila_pendente()
            else:
                messagebox.showwarning("Aviso", "Nenhuma música encontrada.")
        else:
            # Modo offline - adiciona à fila
            self.manager.adicionar_a_fila(playlist_id, musicas)
            messagebox.showinfo(
                "Modo Offline",
                f"API offline.\n{len(musicas)} músicas adicionadas à fila.\n\n"
                "Elas serão sincronizadas quando a API voltar."
            )
            self.log(f"Adicionado à fila: {len(musicas)} músicas")
            self.verificar_fila_pendente()
    
    def exportar_txt(self):
        """Exporta lista para arquivo texto"""
        pasta = self.pasta_var.get()
        playlist_url = self.playlist_var.get()

        if not pasta:
            messagebox.showerror("Erro", "Selecione a pasta de músicas.")
            return
            
        musicas = self.manager.obter_musicas(pasta)
        filename = self.manager.exportar_para_txt(musicas, playlist_url or "N/A")
        
        messagebox.showinfo(
            "Exportado", 
            f"Lista exportada para:\n{filename}"
        )
        self.log(f"✓ Exportado: {filename}")
    
    def sincronizar_fila(self):
        """Tenta processar fila pendente"""
        self.log("Tentando sincronizar fila...")
        sucesso, mensagem = self.manager.processar_fila(self.log)
        
        if sucesso:
            messagebox.showinfo("Sincronização", mensagem)
            self.verificar_fila_pendente()
            if len(self.manager.queue) == 0:
                self.queue_label.config(text="")
                self.btn_sync.config(state=tk.DISABLED)
        else:
            messagebox.showwarning("Offline", mensagem)

# ===== EXECUÇÃO =====

if __name__ == "__main__":
    root = tk.Tk()
    app = SpotifyApp(root)
    root.mainloop()