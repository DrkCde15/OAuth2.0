import os
import requests
import sqlite3
import json
from flask import Flask, redirect, request, render_template, session, url_for
from dotenv import load_dotenv
from dataclasses import dataclass
from oauthlib.oauth2 import WebApplicationClient

load_dotenv()

server = Flask(__name__, template_folder="../frontend/templates")
server.secret_key = os.getenv("APP_SECRET_KEY")

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("SECRET_KEY_CLIENT")

# Configuração do Cliente OAuth2
client = WebApplicationClient(client_id=CLIENT_ID)

@dataclass
class GoogleHosts:
    authorization_endpoint: str
    token_endpoint: str
    userinfo_endpoint: str
    certs: str

def get_google_oauth_hosts():
    response = requests.get("https://accounts.google.com/.well-known/openid-configuration")
    if response.status_code != 200:
        raise Exception("Não foi possível recuperar os endpoints do Google OAuth")
    
    data = response.json()
    return GoogleHosts(
        authorization_endpoint=data.get("authorization_endpoint"), 
        token_endpoint=data.get("token_endpoint"), 
        userinfo_endpoint=data.get("userinfo_endpoint"), 
        certs=data.get("jwks_uri")
    )

# Configuração do caminho do banco de dados
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database.db")

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@server.route("/")
def index():
    return render_template("index.html")

@server.route("/perfil")
def perfil():
    if "user" not in session:
        return redirect(url_for("index"))
    
    # Busca o usuário atualizado no banco de dados
    user_id = session["user"]["id"]
    db = get_db_connection()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    db.close()

    return render_template("perfil.html", user=dict(user))

@server.route("/auth/login", methods=["GET"])
def login():
    hosts = get_google_oauth_hosts()
    authorization_url = client.prepare_request_uri(
        uri=hosts.authorization_endpoint,
        redirect_uri="https://localhost:8080/auth/callback",
        scope=["openid", "email", "profile"]
    )
    return redirect(location=authorization_url, code=302)

@server.route("/auth/callback")
def callback():
    # 1. Pegar o código de autorização que o Google enviou
    code = request.args.get("code")
    hosts = get_google_oauth_hosts()

    # 2. Trocar o código pelo Token de Acesso
    token_url, headers, body = client.prepare_token_request(
        token_url=hosts.token_endpoint,
        authorization_response=request.url.replace("http://", "https://"), # Garante HTTPS no callback
        redirect_url=request.base_url.replace("http://", "https://"),
        code=code
    )
    
    token_response = requests.post(
        token_url,
        headers=headers,
        data=body,
        auth=(CLIENT_ID, CLIENT_SECRET),
    )

    # Analisar o token retornado
    client.parse_request_body_response(json.dumps(token_response.json()))

    # 3. Usar o token para pegar os dados do usuário no Google
    uri, headers, body = client.add_token(hosts.userinfo_endpoint)
    user_info_response = requests.get(uri, headers=headers, data=body)

    if user_info_response.json().get("email_verified"):
        google_user = user_info_response.json()
        user_id = google_user["sub"]
        user_email = google_user["email"]
        user_name = google_user["name"]
        user_pic = google_user["picture"]

        # 4. Salvar ou atualizar o usuário no SQLite3
        db = get_db_connection()
        db.execute(
            "INSERT OR REPLACE INTO users (id, name, email, profile_pic) VALUES (?, ?, ?, ?)",
            (user_id, user_name, user_email, user_pic),
        )
        db.commit()
        db.close()

        # 5. Salvar na sessão e ir para o perfil
        session["user"] = {"id": user_id, "name": user_name, "email": user_email}
        return redirect(url_for("perfil"))
    else:
        return "Requisição de login falhou ou e-mail não verificado pelo Google.", 400

@server.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

if __name__ == "__main__":
    server.run(debug=True, port=8080, ssl_context="adhoc")
