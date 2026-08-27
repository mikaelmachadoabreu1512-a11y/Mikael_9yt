import asyncio
import json
import os
import random
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path("community_bot.sqlite3")
COLOR = discord.Color(0x2B2D31)
E = {
    "verificar": "<:verificar:1542264790154485932>",
    "ticket": "<:ticket:1542264788942323954>", "support": "<:suporte:1542264787600146553>",
    "ok": "✓", "staff": "<:staff:1542264784047702056>",
    "room": "<:salas:1542264782596350132>", "exit": "<:sair:1542264784849822362>",
    "remove": "<:remover:1542264780201529484>", "clock": "<:relogio:1542264778662215811>",
    "trophy": "<:ranking_trofeu:1542264771229060227>", "gift": "<:presente:1542264773570330684>",
    "config": "", "pc": "<:computador:1542264733510533210>",
    "lock": "<:cadeado_privado:1542264731237359667>", "block": "<:bloqueado:1542264730159292476>",
    "refresh": "<:atualizar:1542264728238432296>", "bell": "<:anuncio_animado:1542264725583167518>",
    "alert": "<:alerta_staff_animado:1542264724195119196>", "add": "<:adicionar:1542264721003122729>",
    "edit": "<:editar:1542264737079894066>", "coins": "<:coins:1542264732340199495>",
    "video": "<:free_fire:1542264744235503696>", "error": "<:erro_animado:1542264742822019102>",
    "emulator": "<:emulador_bluestacks:1542264740061913128>", "user": "<:perfil_usuario:1542264768289833052>",
}

def embed(title: str, text: str = "") -> discord.Embed:
    return discord.Embed(title=f"╭ {title} ╮", description=text, color=COLOR, timestamp=datetime.now(timezone.utc))

def with_banner(card: discord.Embed, url: Optional[str]) -> discord.Embed:
    if url and url.startswith(("https://", "http://")):
        card.set_image(url=url)
    return card

class Store:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(DB_PATH)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS settings(guild_id INTEGER PRIMARY KEY, owner_role INTEGER, staff_role INTEGER, member_role INTEGER, logs_channel INTEGER, ticket_category INTEGER, anti_link INTEGER DEFAULT 1, call_category INTEGER, call_limit INTEGER DEFAULT 1, call_minutes INTEGER DEFAULT 60);
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER,channel_id INTEGER,user_id INTEGER,status TEXT DEFAULT 'open');
        CREATE TABLE IF NOT EXISTS contents(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER,name TEXT,description TEXT,video_url TEXT,file_url TEXT,banner_url TEXT,active INTEGER DEFAULT 1,channel_id INTEGER,message_id INTEGER);
        CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY,content_id INTEGER,used_by INTEGER,used_at TEXT,expires_at TEXT);
        CREATE TABLE IF NOT EXISTS wallets(guild_id INTEGER,user_id INTEGER,xp INTEGER DEFAULT 0,coins INTEGER DEFAULT 0,last_daily TEXT,PRIMARY KEY(guild_id,user_id));
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER,name TEXT,cost INTEGER,file_url TEXT,active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER,name TEXT,description TEXT,prize TEXT,starts_at TEXT,banner_url TEXT,capacity INTEGER DEFAULT 48,status TEXT DEFAULT 'draft',channel_id INTEGER,message_id INTEGER);
        CREATE TABLE IF NOT EXISTS event_entries(event_id INTEGER,user_id INTEGER,PRIMARY KEY(event_id,user_id));
        CREATE TABLE IF NOT EXISTS temp_calls(channel_id INTEGER PRIMARY KEY,guild_id INTEGER,owner_id INTEGER,created_at TEXT);
        CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER,name TEXT NOT NULL,description TEXT,file_url TEXT NOT NULL,active INTEGER DEFAULT 1,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS licenses(code TEXT PRIMARY KEY,guild_id INTEGER NOT NULL,kind TEXT NOT NULL,amount INTEGER DEFAULT 0,file_id INTEGER,uses_left INTEGER NOT NULL,expires_at TEXT,used_by TEXT DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS sensi_config(guild_id INTEGER PRIMARY KEY,mobile_channel INTEGER,emulator_channel INTEGER,mobile_cost INTEGER DEFAULT 100,emulator_cost INTEGER DEFAULT 100,mobile_banner TEXT,emulator_banner TEXT);
        CREATE TABLE IF NOT EXISTS security_config(guild_id INTEGER PRIMARY KEY,staff_panel_channel INTEGER,moderation_logs_channel INTEGER,ai_channel INTEGER,ai_logs_channel INTEGER,ai_enabled INTEGER DEFAULT 0,emergency_enabled INTEGER DEFAULT 0,warn_timeout_at INTEGER DEFAULT 3,warn_timeout_minutes INTEGER DEFAULT 60,warn_ban_at INTEGER DEFAULT 10,dm_enabled INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS moderation_warnings(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER NOT NULL,user_id INTEGER NOT NULL,staff_id INTEGER NOT NULL,reason TEXT NOT NULL,evidence TEXT,created_at TEXT NOT NULL,active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS blocked_words(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER NOT NULL,word TEXT NOT NULL COLLATE NOCASE,created_by INTEGER NOT NULL,created_at TEXT NOT NULL,UNIQUE(guild_id,word));
        CREATE TABLE IF NOT EXISTS ai_reports(id INTEGER PRIMARY KEY AUTOINCREMENT,guild_id INTEGER NOT NULL,channel_id INTEGER NOT NULL,message_id INTEGER NOT NULL,author_id INTEGER NOT NULL,content TEXT NOT NULL,summary TEXT,created_at TEXT NOT NULL,UNIQUE(guild_id,message_id));
        CREATE TABLE IF NOT EXISTS event_settings(guild_id INTEGER PRIMARY KEY,event_channel INTEGER,team_category INTEGER,team_logs_channel INTEGER,admin_channel INTEGER);
        CREATE TABLE IF NOT EXISTS event_teams(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id INTEGER NOT NULL,name TEXT NOT NULL,owner_id INTEGER NOT NULL,join_code TEXT NOT NULL UNIQUE,channel_id INTEGER,status TEXT DEFAULT 'open',created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS event_team_members(team_id INTEGER NOT NULL,user_id INTEGER NOT NULL,ff_id TEXT,PRIMARY KEY(team_id,user_id));
        """)
        # Migrations are intentionally idempotent so an existing Railway database keeps working.
        for column, definition in {
            "ticket_panel_channel": "INTEGER", "ticket_banner": "TEXT", "ticket_title": "TEXT",
            "ticket_text": "TEXT", "call_panel_channel": "INTEGER", "call_banner": "TEXT",
            "call_title": "TEXT", "call_text": "TEXT", "setup_resources": "TEXT DEFAULT '[]'", "redeem_channel": "INTEGER",
        }.items():
            try:
                self.conn.execute(f"ALTER TABLE settings ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError:
                pass
        for column, definition in {"team_size": "INTEGER DEFAULT 1", "mode": "TEXT DEFAULT 'BR'"}.items():
            try:
                self.conn.execute(f"ALTER TABLE events ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError:
                pass
        self.conn.commit()
    def settings(self, guild_id: int) -> sqlite3.Row:
        self.conn.execute("INSERT OR IGNORE INTO settings(guild_id) VALUES(?)", (guild_id,)); self.conn.commit()
        return self.conn.execute("SELECT * FROM settings WHERE guild_id=?", (guild_id,)).fetchone()
    def wallet(self,guild_id:int,user_id:int)->sqlite3.Row:
        self.conn.execute("INSERT OR IGNORE INTO wallets(guild_id,user_id) VALUES(?,?)",(guild_id,user_id));self.conn.commit()
        return self.conn.execute("SELECT * FROM wallets WHERE guild_id=? AND user_id=?",(guild_id,user_id)).fetchone()
    def add_wallet(self,guild_id:int,user_id:int,xp:int=0,coins:int=0)->None:
        self.wallet(guild_id,user_id);self.conn.execute("UPDATE wallets SET xp=xp+?,coins=coins+? WHERE guild_id=? AND user_id=?",(xp,coins,guild_id,user_id));self.conn.commit()

store=Store()
intents=discord.Intents.default();intents.members=True;intents.message_content=True;intents.voice_states=True
bot=commands.Bot(command_prefix="?",intents=intents)

def security_settings(guild_id: int) -> sqlite3.Row:
    store.conn.execute("INSERT OR IGNORE INTO security_config(guild_id) VALUES(?)", (guild_id,)); store.conn.commit()
    return store.conn.execute("SELECT * FROM security_config WHERE guild_id=?", (guild_id,)).fetchone()

def active_warning_count(guild_id: int, user_id: int) -> int:
    return store.conn.execute("SELECT COUNT(*) FROM moderation_warnings WHERE guild_id=? AND user_id=? AND active=1", (guild_id, user_id)).fetchone()[0]

def owner(member: discord.Member)->bool:
    s=store.settings(member.guild.id)
    return member.guild_permissions.administrator or member.id==member.guild.owner_id or bool(s["owner_role"] and any(r.id==s["owner_role"] for r in member.roles))
def staff(member: discord.Member)->bool:
    s=store.settings(member.guild.id)
    return owner(member) or bool(s["staff_role"] and any(r.id==s["staff_role"] for r in member.roles))
async def log(guild:discord.Guild,text:str)->None:
    channel=guild.get_channel(store.settings(guild.id)["logs_channel"])
    if isinstance(channel,discord.TextChannel): await channel.send(embed=embed(f"{E['alert']}・LOG",text))

async def moderation_log(guild: discord.Guild, card: discord.Embed, view: Optional[discord.ui.View] = None) -> None:
    settings=security_settings(guild.id);channel=guild.get_channel(settings["moderation_logs_channel"])
    if isinstance(channel, discord.TextChannel): await channel.send(embed=card, view=view)

class RoleSelect(discord.ui.RoleSelect):
    def __init__(self,field:str): super().__init__(placeholder="Selecione um cargo",min_values=1,max_values=1);self.field=field
    async def callback(self,i:discord.Interaction):
        store.conn.execute(f"UPDATE settings SET {self.field}=? WHERE guild_id=?",(self.values[0].id,i.guild_id));store.conn.commit();await i.response.send_message(f"{E['ok']} Cargo salvo.",ephemeral=True)
class ChannelSelect(discord.ui.ChannelSelect):
    def __init__(self,field:str,category:bool=False): super().__init__(placeholder="Selecione um canal",channel_types=[discord.ChannelType.category] if category else [discord.ChannelType.text],min_values=1,max_values=1);self.field=field
    async def callback(self,i:discord.Interaction):
        store.conn.execute(f"UPDATE settings SET {self.field}=? WHERE guild_id=?",(self.values[0].id,i.guild_id));store.conn.commit();await i.response.send_message(f"{E['ok']} Canal salvo.",ephemeral=True)
class OneSelectView(discord.ui.View):
    def __init__(self,item): super().__init__(timeout=120);self.add_item(item)

TICKET_TYPES = {
    "suporte": ("Suporte", "Dúvidas, problemas gerais ou ajuda.", E["support"]),
    "sensi": ("Problema com Sensi", "Ajuda com geração Mobile ou Emulador.", E["config"]),
    "codigo": ("Resgatar código de vídeo", "Problemas ao usar uma licença, arquivo ou código.", E["gift"]),
    "evento": ("Evento", "Inscrições, equipes, prêmio ou informações de evento.", E["trophy"]),
    "cargo": ("Resgatar cargo", "Solicite a análise de um cargo ou recompensa.", E["staff"]),
    "divulgacao": ("Divulgação / parceria", "Envie sua solicitação para avaliação.", E["bell"]),
}

class TicketTypeSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="Selecione o tipo de atendimento", custom_id="ticket:type", min_values=1, max_values=1,
            options=[discord.SelectOption(label=name, value=key, description=description, emoji=emoji) for key, (name, description, emoji) in TICKET_TYPES.items()])
    async def callback(self, i: discord.Interaction):
        await open_ticket(i, self.values[0])

class TicketOpenView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketTypeSelect())

async def open_ticket(i: discord.Interaction, kind: str) -> None:
        """Creates a single private ticket for the selected service."""
        s=store.settings(i.guild_id);cat=i.guild.get_channel(s["ticket_category"])
        if not isinstance(cat,discord.CategoryChannel): await i.response.send_message(f"{E['error']} A categoria de tickets ainda não foi configurada.",ephemeral=True);return
        existing=store.conn.execute("SELECT 1 FROM tickets WHERE guild_id=? AND user_id=? AND status='open'",(i.guild_id,i.user.id)).fetchone()
        if existing: await i.response.send_message(f"{E['error']} Você já possui um ticket aberto.",ephemeral=True);return
        overwrites={i.guild.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)}
        if s["staff_role"]:
            role=i.guild.get_role(s["staff_role"])
            if role: overwrites[role]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
        type_name, type_text, _ = TICKET_TYPES[kind]
        ch=await cat.create_text_channel(f"ticket-{kind}-{i.user.name}"[:95],overwrites=overwrites,reason="Ticket aberto")
        store.conn.execute("INSERT INTO tickets(guild_id,channel_id,user_id) VALUES(?,?,?)",(i.guild_id,ch.id,i.user.id));store.conn.commit()
        card=embed(f"{E['support']}・{type_name.upper()}",f"{E['user']} {i.user.mention}\n\n{type_text}\n\n{E['clock']} Explique seu pedido com o máximo de detalhes. A equipe responderá em breve.")
        await ch.send(content=i.user.mention,embed=with_banner(card,s["ticket_banner"]),view=TicketControlView())
        await i.response.send_message(f"{E['ok']} Atendimento criado: {ch.mention}",ephemeral=True)
class TicketControlView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="Assumir",emoji=E["staff"],style=discord.ButtonStyle.secondary,custom_id="ticket:claim")
    async def claim(self,i:discord.Interaction,b:discord.ui.Button):
        if not isinstance(i.user,discord.Member) or not staff(i.user): await i.response.send_message(f"{E['block']} Apenas a equipe pode assumir tickets.",ephemeral=True);return
        row=store.conn.execute("SELECT * FROM tickets WHERE channel_id=? AND status='open'",(i.channel_id,)).fetchone()
        if not row: await i.response.send_message("Este ticket não está aberto.",ephemeral=True);return
        await i.response.send_message(embed=embed(f"{E['staff']}・ATENDIMENTO ASSUMIDO",f"Este atendimento agora é responsabilidade de {i.user.mention}."))
        await log(i.guild,f"{E['staff']} {i.user.mention} assumiu {i.channel.mention}.")
    @discord.ui.button(label="Call de atendimento",emoji=E["room"],style=discord.ButtonStyle.secondary,custom_id="ticket:call")
    async def service_call(self,i:discord.Interaction,b:discord.ui.Button):
        if not isinstance(i.user,discord.Member) or not staff(i.user): await i.response.send_message(f"{E['block']} Apenas a equipe pode criar a call de atendimento.",ephemeral=True);return
        row=store.conn.execute("SELECT * FROM tickets WHERE channel_id=? AND status='open'",(i.channel_id,)).fetchone()
        if not row: await i.response.send_message("Ticket não encontrado.",ephemeral=True);return
        category=i.channel.category
        member=i.guild.get_member(row["user_id"])
        overwrites={i.guild.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,connect=True)}
        if member: overwrites[member]=discord.PermissionOverwrite(view_channel=True,connect=True)
        ch=await i.guild.create_voice_channel(f"atendimento-{row['id']}",category=category,overwrites=overwrites,reason="Call de atendimento")
        await i.response.send_message(f"{E['room']} Call de atendimento criada: {ch.mention}")
    @discord.ui.button(label="Fechar",emoji=E["remove"],style=discord.ButtonStyle.danger,custom_id="ticket:close")
    async def close(self,i:discord.Interaction,b:discord.ui.Button):
        row=store.conn.execute("SELECT * FROM tickets WHERE channel_id=? AND status='open'",(i.channel_id,)).fetchone()
        if not row or not isinstance(i.user,discord.Member) or not staff(i.user): await i.response.send_message(f"{E['block']} Apenas a equipe pode fechar tickets.",ephemeral=True);return
        store.conn.execute("UPDATE tickets SET status='closed' WHERE id=?",(row["id"],));store.conn.commit();await i.response.send_message(f"{E['ok']} Ticket encerrado. Este canal será apagado em 5 segundos.");await log(i.guild,f"{E['remove']} {i.user.mention} fechou o ticket `{row['id']}`.");await asyncio.sleep(5);await i.channel.delete(reason="Ticket encerrado")

class ContentRedeemModal(discord.ui.Modal,title="Usar código"):
    code=discord.ui.TextInput(label="Código do vídeo",max_length=40)
    def __init__(self,content_id:int): super().__init__();self.content_id=content_id
    async def on_submit(self,i:discord.Interaction):
        code=str(self.code).strip().upper();row=store.conn.execute("SELECT c.*,x.file_url,x.name FROM codes c JOIN contents x ON x.id=c.content_id WHERE c.code=?",(code,)).fetchone()
        if not row or row["content_id"]!=self.content_id or row["used_by"] or not row["file_url"]: await i.response.send_message("Código inválido, usado ou expirado.",ephemeral=True);return
        try: await i.user.send(embed=embed(f"{E['gift']}・CONTEÚDO LIBERADO",f"**{row['name']}**\n\n{row['file_url']}"))
        except discord.Forbidden: await i.response.send_message("Abra sua DM e tente novamente; o código não foi usado.",ephemeral=True);return
        store.conn.execute("UPDATE codes SET used_by=?,used_at=? WHERE code=?",(i.user.id,datetime.now(timezone.utc).isoformat(),code));store.conn.commit();store.add_wallet(i.guild_id,i.user.id,xp=50,coins=50)
        await i.response.send_message(f"{E['ok']} Conteúdo enviado na sua DM.",ephemeral=True)
class ContentView(discord.ui.View):
    def __init__(self,content_id:int,video_url:str):
        super().__init__(timeout=None);self.add_item(discord.ui.Button(label="Assistir ao vídeo",emoji=E["pc"],url=video_url));self.add_item(ContentRedeemButton(content_id))
class ContentRedeemButton(discord.ui.Button):
    def __init__(self,content_id:int): super().__init__(label="Usar código",emoji=E["gift"],style=discord.ButtonStyle.secondary,custom_id=f"content:{content_id}");self.content_id=content_id
    async def callback(self,i:discord.Interaction): await i.response.send_modal(ContentRedeemModal(self.content_id))

class GeneralRedeemModal(discord.ui.Modal,title="Resgatar código"):
    code=discord.ui.TextInput(label="Código de 10 caracteres",max_length=10)
    async def on_submit(self,i):
        value="".join(str(self.code).upper().split());row=store.conn.execute("SELECT * FROM licenses WHERE code=? AND guild_id=?",(value,i.guild_id)).fetchone()
        if not row or row["uses_left"]<1 or (row["expires_at"] and datetime.fromisoformat(row["expires_at"])<datetime.now(timezone.utc)):
            await i.response.send_message(f"{E['error']} Código inválido, vencido ou esgotado.",ephemeral=True);return
        used=set(json.loads(row["used_by"] or "[]"))
        if i.user.id in used:
            await i.response.send_message(f"{E['error']} Você já usou este código.",ephemeral=True);return
        if row["kind"]=="coins":
            store.add_wallet(i.guild_id,i.user.id,coins=row["amount"]);delivery=f"{E['coins']} **{row['amount']} Coins** foram adicionadas ao seu perfil."
        elif row["kind"]=="file":
            file=store.conn.execute("SELECT * FROM files WHERE id=? AND active=1",(row["file_id"],)).fetchone()
            if not file:await i.response.send_message(f"{E['error']} Este arquivo não está mais disponível.",ephemeral=True);return
            try: await i.user.send(embed=embed(f"{E['gift']}・ARQUIVO LIBERADO",f"**{file['name']}**\n\n{file['file_url']}"))
            except discord.Forbidden:await i.response.send_message(f"{E['error']} Abra sua DM e tente novamente.",ephemeral=True);return
            delivery=f"{E['ok']} Arquivo enviado na sua DM."
        else:
            delivery=f"{E['ok']} Licença **{row['kind']}** ativada. Use o painel de Sensi correspondente e informe este código."
        used.add(i.user.id);store.conn.execute("UPDATE licenses SET uses_left=uses_left-1,used_by=? WHERE code=?",(json.dumps(list(used)),value));store.conn.commit()
        await i.response.send_message(embed=embed(f"{E['gift']}・CÓDIGO RESGATADO",delivery),ephemeral=True)

class RedeemPanelView(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label="Resgatar código",emoji=E["gift"],style=discord.ButtonStyle.success,custom_id="redeem:general")
    async def redeem(self,i,b):await i.response.send_modal(GeneralRedeemModal())

class RedeemChannelView(discord.ui.View):
    def __init__(self):super().__init__(timeout=180)
    @discord.ui.button(label="Selecionar canal",emoji=E["ticket"],style=discord.ButtonStyle.secondary)
    async def select_channel(self,i,b):await i.response.send_message("Selecione o canal do painel de resgates.",view=OneSelectView(ChannelSelect("redeem_channel")),ephemeral=True)
    @discord.ui.button(label="Enviar painel",emoji=E["add"],style=discord.ButtonStyle.success)
    async def send(self,i,b):
        channel=i.guild.get_channel(store.settings(i.guild_id)["redeem_channel"])
        if not isinstance(channel,discord.TextChannel):await i.response.send_message(f"{E['error']} Selecione o canal primeiro.",ephemeral=True);return
        await channel.send(embed=embed(f"{E['gift']}・RESGATAR CÓDIGO",f"{E['video']} Assistiu ao vídeo? Digite o código liberado para receber sua recompensa.\n{E['lock']} Cada código é individual e possui regras de uso."),view=RedeemPanelView())
        await i.response.send_message(f"{E['ok']} Painel enviado em {channel.mention}.",ephemeral=True)

@bot.tree.command(name="configresgate",description="Central privada para configurar resgate de códigos")
async def config_redeem(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    await i.response.send_message(embed=embed(f"{E['gift']}・PAINEL DE RESGATES", "Configure o canal e envie o painel para Coins, arquivos e licenças."),view=RedeemChannelView(),ephemeral=True)

class MainPanelView(discord.ui.View):
    def __init__(self):super().__init__(timeout=300)
    async def route(self,i,command):
        await i.response.send_message(f"{E['config']} Abra `/{command}` para configurar este sistema. Todos os ajustes ficam em painel privado.",ephemeral=True)
    @discord.ui.button(label="Resgates",emoji=E["gift"],style=discord.ButtonStyle.secondary)
    async def redeem(self,i,b):await self.route(i,"configresgate")
    @discord.ui.button(label="Sensi",emoji=E["config"],style=discord.ButtonStyle.secondary)
    async def sensi(self,i,b):await self.route(i,"configsensi")
    @discord.ui.button(label="Tickets",emoji=E["ticket"],style=discord.ButtonStyle.secondary)
    async def tickets(self,i,b):await self.route(i,"configticket")
    @discord.ui.button(label="Eventos",emoji=E["trophy"],style=discord.ButtonStyle.secondary)
    async def events(self,i,b):await self.route(i,"configeventos")
    @discord.ui.button(label="Calls",emoji=E["room"],style=discord.ButtonStyle.secondary)
    async def calls(self,i,b):await self.route(i,"configcalls")
    @discord.ui.button(label="Segurança",emoji=E["staff"],style=discord.ButtonStyle.secondary)
    async def security(self,i,b):await self.route(i,"configpainelstaff")

@bot.tree.command(name="painel",description="Central privada de todos os painéis do bot")
async def panel_hub(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    await i.response.send_message(embed=embed(f"{E['config']}・CENTRAL DE PAINÉIS", "Escolha o sistema que deseja configurar. Cada área tem canal, banner, texto, publicação e histórico próprios."),view=MainPanelView(),ephemeral=True)

class EventJoinView(discord.ui.View):
    def __init__(self,event_id:int):
        super().__init__(timeout=None);self.event_id=event_id
        self.children[0].custom_id=f"event:join:{event_id}"
        self.children[1].custom_id=f"event:team:{event_id}"
        self.children[2].custom_id=f"event:code:{event_id}"
    @discord.ui.button(label="Participar solo",emoji=E["gift"],style=discord.ButtonStyle.secondary,custom_id="event:join")
    async def join(self,i:discord.Interaction,b:discord.ui.Button):
        event=store.conn.execute("SELECT * FROM events WHERE id=?",(self.event_id,)).fetchone()
        if not event or event["status"]!="open": await i.response.send_message(f"{E['error']} Inscrições fechadas.",ephemeral=True);return
        if event["team_size"]>1: await i.response.send_message(f"{E['alert']} Este evento é em equipe. Crie uma equipe ou entre com o código do líder.",ephemeral=True);return
        total=store.conn.execute("SELECT COUNT(*) FROM event_entries WHERE event_id=?",(self.event_id,)).fetchone()[0]
        if total>=event["capacity"]: await i.response.send_message(f"{E['error']} Evento cheio.",ephemeral=True);return
        try: store.conn.execute("INSERT INTO event_entries(event_id,user_id) VALUES(?,?)",(self.event_id,i.user.id));store.conn.commit()
        except sqlite3.IntegrityError: await i.response.send_message(f"{E['error']} Você já está inscrito.",ephemeral=True);return
        store.add_wallet(i.guild_id,i.user.id,xp=40,coins=25);await i.response.send_message(f"{E['ok']} Inscrição confirmada.",ephemeral=True)
    @discord.ui.button(label="Criar equipe",emoji=E["staff"],style=discord.ButtonStyle.secondary,custom_id="event:team")
    async def create_team(self,i,b):await i.response.send_modal(EventTeamModal(self.event_id))
    @discord.ui.button(label="Entrar com código",emoji=E["ticket"],style=discord.ButtonStyle.secondary,custom_id="event:code")
    async def join_code(self,i,b):await i.response.send_modal(EventTeamCodeModal(self.event_id))

class EventTeamModal(discord.ui.Modal,title="Criar equipe do evento"):
    name=discord.ui.TextInput(label="Nome da equipe",max_length=50)
    ff_id=discord.ui.TextInput(label="Seu ID oficial do Free Fire",max_length=25)
    def __init__(self,event_id:int):super().__init__();self.event_id=event_id
    async def on_submit(self,i):
        event=store.conn.execute("SELECT * FROM events WHERE id=?",(self.event_id,)).fetchone()
        if not event or event["status"]!="open" or event["team_size"]<2:await i.response.send_message(f"{E['error']} Este evento não aceita equipes agora.",ephemeral=True);return
        existing=store.conn.execute("SELECT 1 FROM event_team_members m JOIN event_teams t ON t.id=m.team_id WHERE t.event_id=? AND m.user_id=?",(self.event_id,i.user.id)).fetchone()
        if existing:await i.response.send_message(f"{E['error']} Você já faz parte de uma equipe neste evento.",ephemeral=True);return
        cfg=store.conn.execute("SELECT * FROM event_settings WHERE guild_id=?",(i.guild_id,)).fetchone();category=i.guild.get_channel(cfg["team_category"]) if cfg else None
        code="".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        while store.conn.execute("SELECT 1 FROM event_teams WHERE join_code=?",(code,)).fetchone():code="".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        channel_id=None
        if isinstance(category,discord.CategoryChannel):
            overwrites={i.guild.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)}
            channel=await category.create_text_channel(f"equipe-{self.name}"[:95],overwrites=overwrites,reason="Equipe de evento criada");channel_id=channel.id
        cur=store.conn.execute("INSERT INTO event_teams(event_id,name,owner_id,join_code,channel_id,created_at) VALUES(?,?,?,?,?,?)",(self.event_id,str(self.name),i.user.id,code,channel_id,datetime.now(timezone.utc).isoformat()));team_id=cur.lastrowid
        store.conn.execute("INSERT INTO event_team_members(team_id,user_id,ff_id) VALUES(?,?,?)",(team_id,i.user.id,str(self.ff_id)));store.conn.commit()
        if channel_id:
            await channel.send(embed=embed(f"{E['staff']}・EQUIPE CRIADA",f"Líder: {i.user.mention}\n{E['ticket']} Código de entrada: `{code}`\n{E['staff']} Vagas: **1/{event['team_size']}**"))
        try:await i.user.send(embed=embed(f"{E['gift']}・CÓDIGO DA EQUIPE",f"Evento: **{event['name']}**\nEquipe: **{self.name}**\nCódigo: `{code}`\n\nEnvie este código somente aos integrantes da sua equipe."))
        except discord.Forbidden:pass
        await i.response.send_message(f"{E['ok']} Equipe criada. Código enviado na sua DM."+(f" Canal: <#{channel_id}>" if channel_id else ""),ephemeral=True)

class EventTeamCodeModal(discord.ui.Modal,title="Entrar em uma equipe"):
    code=discord.ui.TextInput(label="Código de 6 caracteres",max_length=6)
    ff_id=discord.ui.TextInput(label="Seu ID oficial do Free Fire",max_length=25)
    def __init__(self,event_id:int):super().__init__();self.event_id=event_id
    async def on_submit(self,i):
        team=store.conn.execute("SELECT * FROM event_teams WHERE event_id=? AND join_code=?",(self.event_id,str(self.code).upper())).fetchone();event=store.conn.execute("SELECT * FROM events WHERE id=?",(self.event_id,)).fetchone()
        if not team or not event or event["status"]!="open":await i.response.send_message(f"{E['error']} Código inválido ou evento encerrado.",ephemeral=True);return
        exists=store.conn.execute("SELECT 1 FROM event_team_members m JOIN event_teams t ON t.id=m.team_id WHERE t.event_id=? AND m.user_id=?",(self.event_id,i.user.id)).fetchone()
        size=store.conn.execute("SELECT COUNT(*) FROM event_team_members WHERE team_id=?",(team["id"],)).fetchone()[0]
        if exists:await i.response.send_message(f"{E['error']} Você já está em uma equipe deste evento.",ephemeral=True);return
        if size>=event["team_size"]:await i.response.send_message(f"{E['error']} Esta equipe já está completa.",ephemeral=True);return
        store.conn.execute("INSERT INTO event_team_members(team_id,user_id,ff_id) VALUES(?,?,?)",(team["id"],i.user.id,str(self.ff_id)));store.conn.commit()
        channel=i.guild.get_channel(team["channel_id"])
        if isinstance(channel,discord.TextChannel):
            await channel.set_permissions(i.user,view_channel=True,send_messages=True,read_message_history=True);await channel.send(f"{E['ok']} {i.user.mention} entrou na equipe. Vagas: **{size+1}/{event['team_size']}**")
        await i.response.send_message(f"{E['ok']} Você entrou na equipe **{team['name']}**."+(f" Canal: {channel.mention}" if isinstance(channel,discord.TextChannel) else ""),ephemeral=True)

class CallLimitSelect(discord.ui.Select):
    def __init__(self): super().__init__(placeholder="Quantas pessoas na call?",custom_id="calls:limit",options=[discord.SelectOption(label=str(x),value=str(x),emoji=E["room"]) for x in [2,3,4,5,10,20]])
    async def callback(self,i:discord.Interaction): await i.response.send_message(f"Deseja criar uma call para **{self.values[0]}** pessoas?",view=CallConfirmView(int(self.values[0])),ephemeral=True)
class CallPanel(discord.ui.View):
    def __init__(self): super().__init__(timeout=None);self.add_item(CallLimitSelect())
class CallConfirmView(discord.ui.View):
    def __init__(self,limit:int): super().__init__(timeout=45);self.limit=limit
    @discord.ui.button(label="Criar call",emoji=E["room"],style=discord.ButtonStyle.success)
    async def create(self,i:discord.Interaction,b:discord.ui.Button):
        s=store.settings(i.guild_id);existing=store.conn.execute("SELECT 1 FROM temp_calls WHERE guild_id=? AND owner_id=?",(i.guild_id,i.user.id)).fetchone()
        cat=i.guild.get_channel(s["call_category"])
        if existing or not isinstance(cat,discord.CategoryChannel): await i.response.send_message("Você já tem call ou ela não foi configurada.",ephemeral=True);return
        ch=await cat.create_voice_channel(f"call-{i.user.display_name}",user_limit=self.limit,reason="Call temporária")
        store.conn.execute("INSERT INTO temp_calls(channel_id,guild_id,owner_id,created_at) VALUES(?,?,?,?)",(ch.id,i.guild_id,i.user.id,datetime.now(timezone.utc).isoformat()));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Sua call foi criada: {ch.mention}",ephemeral=True)

SERVER_LAYOUT = {
    "╭・INÍCIO": ["・boas-vindas", "・regras", "・verificação", "・anúncios", "・vídeos"],
    "╭・COMUNIDADE": ["・chat-geral", "・clips-e-fotos", "・sugestões", "・eventos", "・ideias-de-vídeo"],
    "╭・CONTEÚDOS EXCLUSIVOS": ["・gerar-licença-mobile", "・gerar-licença-emulador", "・resgatar-licença", "・conteúdos-e-atualizações"],
    "╭・SUPORTE": ["・abrir-ticket", "・status-do-suporte"],
    "╭・CALLS": ["・crie-sua-call"],
    "╭・EQUIPE": ["・staff-chat", "・logs", "・painel-admin"],
}

async def create_server_structure(guild: discord.Guild) -> int:
    """Creates only missing resources and records the resources created by this bot."""
    made, resource_ids = {}, []
    for category_name, channels in SERVER_LAYOUT.items():
        category = discord.utils.get(guild.categories, name=category_name)
        if not category:
            category = await guild.create_category(category_name, reason="Estrutura do servidor")
            resource_ids.append(category.id)
        for channel_name in channels:
            channel = discord.utils.get(category.text_channels, name=channel_name)
            if not channel:
                channel = await category.create_text_channel(channel_name, reason="Estrutura do servidor")
                resource_ids.append(channel.id)
            made[channel_name] = channel
    roles = ["👑 Dono", "🛡️ Staff", "🎮 Eventos", "🎫 Suporte", "⭐ Membro YouTube", "👤 Membro"]
    for role_name in roles:
        if not discord.utils.get(guild.roles, name=role_name):
            role = await guild.create_role(name=role_name, reason="Estrutura do servidor")
            resource_ids.append(role.id)
    support = discord.utils.get(guild.categories, name="╭・SUPORTE")
    calls = discord.utils.get(guild.categories, name="╭・CALLS")
    staff_role = discord.utils.get(guild.roles, name="🛡️ Staff")
    owner_role = discord.utils.get(guild.roles, name="👑 Dono")
    store.conn.execute("UPDATE settings SET logs_channel=?, ticket_category=?, call_category=?, ticket_panel_channel=?, call_panel_channel=?, staff_role=?, owner_role=?, setup_resources=? WHERE guild_id=?", (
        made["・logs"].id, support.id, calls.id, made["・abrir-ticket"].id, made["・crie-sua-call"].id,
        staff_role.id if staff_role else None, owner_role.id if owner_role else None, json.dumps(resource_ids), guild.id))
    store.conn.commit()
    return len(resource_ids)

class SetupConfirmView(discord.ui.View):
    def __init__(self): super().__init__(timeout=90)
    @discord.ui.button(label="Confirmar criação", emoji=E["add"], style=discord.ButtonStyle.success)
    async def confirm(self, i, button):
        if not isinstance(i.user, discord.Member) or not owner(i.user): await i.response.send_message(f"{E['block']} Apenas o dono.", ephemeral=True); return
        await i.response.defer(ephemeral=True)
        try:
            count = await create_server_structure(i.guild)
            await i.followup.send(f"{E['ok']} Estrutura verificada: **{count}** recurso(s) novo(s) foram criados. Nenhum canal existente foi apagado e nenhum painel público foi enviado automaticamente.", ephemeral=True)
        except discord.Forbidden:
            await i.followup.send(f"{E['error']} O bot não possui permissão para criar canais/cargos. No Discord, dê a ele **Gerenciar Canais** e **Gerenciar Cargos**; o cargo do bot também deve ficar acima dos cargos que ele criará.",ephemeral=True)
        except discord.HTTPException as error:
            await i.followup.send(f"{E['error']} Não foi possível concluir o setup: `{error.status}`. Tente novamente em alguns segundos.",ephemeral=True)
        except Exception as error:
            await i.followup.send(f"{E['error']} Erro no setup: `{type(error).__name__}`. Confira o Console do Railway e me envie esse nome se continuar.",ephemeral=True)
    @discord.ui.button(label="Cancelar", emoji=E["exit"], style=discord.ButtonStyle.secondary)
    async def cancel(self, i, button): await i.response.edit_message(content=f"{E['exit']} Criação cancelada.", embed=None, view=None)

class SetupConfigView(discord.ui.View):
    def __init__(self): super().__init__(timeout=300)
    @discord.ui.button(label="Criar estrutura", emoji=E["add"], style=discord.ButtonStyle.secondary)
    async def create(self, i, button):
        await i.response.send_message(embed=embed(f"{E['config']}・CONFIRMAR ESTRUTURA", "Serão criadas apenas as categorias, canais e cargos que ainda não existem.\n\nOs seus canais atuais não serão apagados. Os painéis serão configurados e enviados depois, por você."), view=SetupConfirmView(), ephemeral=True)
    @discord.ui.button(label="Ver estrutura", emoji=E["pc"], style=discord.ButtonStyle.secondary)
    async def preview(self, i, button):
        text = "\n".join(f"**{category}**\n" + "\n".join(f"• {channel}" for channel in channels) for category, channels in SERVER_LAYOUT.items())
        await i.response.send_message(embed=embed(f"{E['config']}・ESTRUTURA DO SERVIDOR", text), ephemeral=True)
    @discord.ui.button(label="Excluir estrutura do bot", emoji=E["remove"], style=discord.ButtonStyle.danger)
    async def delete(self, i, button):
        await i.response.send_message(f"{E['alert']} Por segurança, a exclusão da estrutura criada pelo bot será adicionada somente com uma confirmação dupla. Ela jamais apagará canais que já existiam no servidor.", ephemeral=True)

@bot.tree.command(name="setupconfig", description="Central privada para estruturar o servidor")
async def setup_config(i: discord.Interaction):
    if not isinstance(i.user, discord.Member) or not owner(i.user): await i.response.send_message(f"{E['block']} Somente o dono pode abrir esta central.", ephemeral=True); return
    await i.response.send_message(embed=embed(f"{E['config']}・SETUP DO SERVIDOR", f"{E['add']} Crie a estrutura profissional do servidor.\n{E['lock']} Nenhum canal atual será apagado.\n{E['edit']} Depois, configure e envie cada painel de forma separada."), view=SetupConfigView(), ephemeral=True)

class TicketConfigView(discord.ui.View):
    def __init__(self): super().__init__(timeout=300)
    @discord.ui.button(label="Canal do painel", emoji=E["ticket"], style=discord.ButtonStyle.secondary)
    async def panel_channel(self, i, button): await i.response.send_message("Selecione o canal onde o painel de atendimento será enviado.", view=OneSelectView(ChannelSelect("ticket_panel_channel")), ephemeral=True)
    @discord.ui.button(label="Categoria privada", emoji=E["lock"], style=discord.ButtonStyle.secondary)
    async def category(self, i, button): await i.response.send_message("Selecione a categoria onde os tickets privados serão criados.", view=OneSelectView(ChannelSelect("ticket_category", category=True)), ephemeral=True)
    @discord.ui.button(label="Cargo da equipe", emoji=E["staff"], style=discord.ButtonStyle.secondary)
    async def role(self, i, button): await i.response.send_message("Selecione o cargo que pode atender, assumir e fechar tickets.", view=OneSelectView(RoleSelect("staff_role")), ephemeral=True)
    @discord.ui.button(label="Editar banner e texto", emoji=E["edit"], style=discord.ButtonStyle.secondary)
    async def edit(self, i, button): await i.response.send_modal(TicketAppearanceModal())
    @discord.ui.button(label="Enviar painel", emoji=E["add"], style=discord.ButtonStyle.success)
    async def send(self, i, button):
        s=store.settings(i.guild_id); channel=i.guild.get_channel(s["ticket_panel_channel"])
        if not isinstance(channel, discord.TextChannel): await i.response.send_message(f"{E['error']} Selecione o canal do painel primeiro.", ephemeral=True); return
        title=s["ticket_title"] or "CENTRAL DE ATENDIMENTO"; text=s["ticket_text"] or "Selecione abaixo o tipo de atendimento que você precisa."
        card=with_banner(embed(f"{E['support']}・{title}", f"{text}\n\n{E['lock']} O atendimento será criado em um canal privado."), s["ticket_banner"])
        await channel.send(embed=card, view=TicketOpenView())
        await i.response.send_message(f"{E['ok']} Painel enviado em {channel.mention}.", ephemeral=True)

class TicketAppearanceModal(discord.ui.Modal, title="Aparência do painel de tickets"):
    title_input=discord.ui.TextInput(label="Título", default="CENTRAL DE ATENDIMENTO", max_length=80)
    text_input=discord.ui.TextInput(label="Texto", default="Selecione abaixo o tipo de atendimento que você precisa.", style=discord.TextStyle.paragraph, max_length=500)
    banner=discord.ui.TextInput(label="Link do banner PNG (680x240 recomendado)", required=False, max_length=400)
    async def on_submit(self, i):
        store.conn.execute("UPDATE settings SET ticket_title=?, ticket_text=?, ticket_banner=? WHERE guild_id=?", (str(self.title_input), str(self.text_input), str(self.banner).strip() or None, i.guild_id)); store.conn.commit()
        await i.response.send_message(f"{E['ok']} Aparência do ticket salva.", ephemeral=True)

@bot.tree.command(name="configticket",description="Central privada de configuração de tickets")
async def config_ticket(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    await i.response.send_message(embed=embed(f"{E['ticket']}・CONFIGURAR TICKETS", "Configure canal, categoria, equipe, texto e banner. Depois use **Enviar painel**."), view=TicketConfigView(), ephemeral=True)

class ContentModal(discord.ui.Modal,title="Criar conteúdo exclusivo"):
    name=discord.ui.TextInput(label="Nome");video=discord.ui.TextInput(label="Link do vídeo");file=discord.ui.TextInput(label="Link do arquivo/conteúdo");description=discord.ui.TextInput(label="Descrição",required=False,style=discord.TextStyle.paragraph)
    async def on_submit(self,i:discord.Interaction):
        cur=store.conn.execute("INSERT INTO contents(guild_id,name,description,video_url,file_url) VALUES(?,?,?,?,?)",(i.guild_id,str(self.name),str(self.description),str(self.video),str(self.file)));store.conn.commit();await i.response.send_message(f"{E['ok']} Conteúdo criado. ID: `{cur.lastrowid}`",ephemeral=True)
@bot.tree.command(name="configconteudos",description="Cria conteúdo exclusivo")
async def config_contents(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message("Somente o dono.",ephemeral=True);return
    await i.response.send_modal(ContentModal())
@bot.tree.command(name="gerarcodigos",description="Gera códigos para um conteúdo")
async def generate_codes(i:discord.Interaction,conteudo_id:int,prefixo:str,quantidade:app_commands.Range[int,1,100]=1,digitos:app_commands.Range[int,6,7]=6):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message("Somente o dono.",ephemeral=True);return
    content=store.conn.execute("SELECT * FROM contents WHERE id=? AND guild_id=?",(conteudo_id,i.guild_id)).fetchone()
    if not content: await i.response.send_message("Conteúdo não encontrado.",ephemeral=True);return
    prefix=re.sub(r"[^A-Z0-9]","",prefixo.upper())[:12];codes=[]
    while len(codes)<quantidade:
        code=f"{prefix}-{random.randint(0,10**digitos-1):0{digitos}d}"
        try: store.conn.execute("INSERT INTO codes(code,content_id) VALUES(?,?)",(code,conteudo_id));codes.append(code)
        except sqlite3.IntegrityError: pass
    store.conn.commit();await i.response.send_message(embed=embed(f"{E['gift']}・CÓDIGOS GERADOS","\n".join(f"`{x}`" for x in codes)),ephemeral=True)
@bot.tree.command(name="publicarconteudo",description="Publica painel de conteúdo")
async def publish_content(i:discord.Interaction,conteudo_id:int,canal:discord.TextChannel):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message("Somente o dono.",ephemeral=True);return
    c=store.conn.execute("SELECT * FROM contents WHERE id=? AND guild_id=?",(conteudo_id,i.guild_id)).fetchone()
    if not c: await i.response.send_message("Conteúdo não encontrado.",ephemeral=True);return
    em=embed(f"{E['gift']}・{c['name'].upper()}",f"{c['description']}\n\n{E['pc']} Assista ao vídeo, encontre o código e resgate na DM.")
    msg=await canal.send(embed=em,view=ContentView(c["id"],c["video_url"]));store.conn.execute("UPDATE contents SET channel_id=?,message_id=? WHERE id=?",(canal.id,msg.id,c["id"]));store.conn.commit();await i.response.send_message("Publicado.",ephemeral=True)

# ── Licenças, arquivos e sensi ──────────────────────────────────────────────
def random_license() -> str:
    alphabet="ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choice(alphabet) for _ in range(10))
def sensi_settings(guild_id:int)->sqlite3.Row:
    store.conn.execute("INSERT OR IGNORE INTO sensi_config(guild_id) VALUES(?)",(guild_id,));store.conn.commit()
    return store.conn.execute("SELECT * FROM sensi_config WHERE guild_id=?",(guild_id,)).fetchone()
def safe_numbers(seed:str,level:str)->list[int]:
    rng=random.Random(f"{seed}:{level}")
    base={"alta":178,"media":158,"baixa":138}.get(level.lower(),158)
    return [max(80,min(198,base+rng.choice([-23,-17,-12,-7,6,11,18,23]))) for _ in range(6)]
def local_sensi(name:str,device:str,level:str,kind:str)->str:
    values=safe_numbers(f"{name}:{device}:{kind}",level)
    if kind=="mobile":
        return f"{E['pc']} **Modelo:** {device}\n{E['config']} **Geral:** `{values[0]}`\n**Ponto vermelho:** `{values[1]}`\n**Mira 2x:** `{values[2]}`\n**Mira 4x:** `{values[3]}`\n**AWM:** `{values[4]}`\n**Olhadinha:** `{values[5]}`\n**Botão de tiro:** `{random.choice([42,43,46,47,49,52])}%`\n**DPI recomendado:** `{random.choice([411,423,437,451,467,483])}`"
    return f"{E['pc']} **Emulador/mouse:** {device}\n{E['config']} **DPI do mouse:** `{random.choice([720,760,820,880,940,980])}`\n**Sensibilidade X:** `{values[0]}`\n**Sensibilidade Y:** `{values[1]}`\n**Ponto vermelho:** `{values[2]}`\n**Mira 2x:** `{values[3]}`\n**Mira 4x:** `{values[4]}`"
async def gemini_sensi(prompt:str)->Optional[str]:
    key=os.getenv("GEMINI_API_KEY","").strip();model=os.getenv("GEMINI_MODEL","gemini-2.0-flash").strip()
    if not key:return None
    url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
            async with session.post(url,json={"contents":[{"parts":[{"text":prompt}]}]}) as response:data=await response.json()
        return data["candidates"][0]["content"]["parts"][0]["text"][:1800]
    except Exception:return None
class LicenseModal(discord.ui.Modal,title="Gerar licenças"):
    quantity=discord.ui.TextInput(label="Quantidade",default="1",max_length=3)
    uses=discord.ui.TextInput(label="Usos por licença",default="1",max_length=4)
    days=discord.ui.TextInput(label="Validade em dias (0 = sem prazo)",default="0",max_length=4)
    def __init__(self,kind:str,file_id:Optional[int]=None):super().__init__();self.kind,self.file_id=kind,file_id
    async def on_submit(self,i:discord.Interaction):
        try:q=max(1,min(100,int(str(self.quantity))));uses=max(1,min(9999,int(str(self.uses))));days=max(0,min(365,int(str(self.days))))
        except ValueError:await i.response.send_message("Use somente números válidos.",ephemeral=True);return
        codes=[];expires=(datetime.now(timezone.utc)+timedelta(days=days)).isoformat() if days else None
        while len(codes)<q:
            code=random_license()
            try:store.conn.execute("INSERT INTO licenses(code,guild_id,kind,file_id,uses_left,expires_at) VALUES(?,?,?,?,?,?)",(code,i.guild_id,self.kind,self.file_id,uses,expires));codes.append(code)
            except sqlite3.IntegrityError:pass
        store.conn.commit();await i.response.send_message(embed=embed(f"{E['gift']}・LICENÇAS GERADAS","\n".join(f"`{code}`" for code in codes)),ephemeral=True)
class GenerateHub(discord.ui.View):
    def __init__(self,guild_id:int):super().__init__(timeout=300);self.guild_id=guild_id
    @discord.ui.button(label="Licença Mobile",emoji=E["pc"],style=discord.ButtonStyle.secondary)
    async def mobile(self,i,b):await i.response.send_modal(LicenseModal("mobile"))
    @discord.ui.button(label="Licença Emulador",emoji=E["pc"],style=discord.ButtonStyle.secondary)
    async def emu(self,i,b):await i.response.send_modal(LicenseModal("emulator"))
    @discord.ui.button(label="Licença ambos",emoji=E["gift"],style=discord.ButtonStyle.secondary)
    async def both(self,i,b):await i.response.send_modal(LicenseModal("both"))
    @discord.ui.button(label="Código de Coins",emoji=E["gift"],style=discord.ButtonStyle.success)
    async def coins(self,i,b):await i.response.send_modal(CoinsLicenseModal())
    @discord.ui.button(label="Código de arquivo",emoji=E["ticket"],style=discord.ButtonStyle.secondary)
    async def file(self,i,b):
        files=store.conn.execute("SELECT * FROM files WHERE guild_id=? AND active=1",(i.guild_id,)).fetchall()
        if not files:await i.response.send_message("Crie um arquivo primeiro usando `/criararquivo`.",ephemeral=True);return
        await i.response.send_message("Selecione o arquivo:",view=FileLicenseView(files),ephemeral=True)
class CoinsLicenseModal(LicenseModal,title="Gerar código de Coins"):
    amount=discord.ui.TextInput(label="Coins por resgate",default="100",max_length=6)
    def __init__(self):super().__init__("coins")
    async def on_submit(self,i):
        try:amount=max(1,min(100000,int(str(self.amount))));q=max(1,min(100,int(str(self.quantity))));uses=max(1,min(9999,int(str(self.uses))));days=max(0,min(365,int(str(self.days))))
        except ValueError:await i.response.send_message("Use somente números válidos.",ephemeral=True);return
        expires=(datetime.now(timezone.utc)+timedelta(days=days)).isoformat() if days else None;codes=[]
        while len(codes)<q:
            code=random_license()
            try:store.conn.execute("INSERT INTO licenses(code,guild_id,kind,amount,uses_left,expires_at) VALUES(?,?,?,?,?,?)",(code,i.guild_id,"coins",amount,uses,expires));codes.append(code)
            except sqlite3.IntegrityError:pass
        store.conn.commit();await i.response.send_message(embed=embed(f"{E['gift']}・CÓDIGOS DE COINS","\n".join(f"`{x}`" for x in codes)),ephemeral=True)
class FileLicenseSelect(discord.ui.Select):
    def __init__(self,files):super().__init__(placeholder="Selecione o arquivo",options=[discord.SelectOption(label=r["name"][:100],value=str(r["id"]),description=r["description"][:100]) for r in files[:25]])
    async def callback(self,i):await i.response.send_modal(LicenseModal("file",int(self.values[0])))
class FileLicenseView(discord.ui.View):
    def __init__(self,files):super().__init__(timeout=120);self.add_item(FileLicenseSelect(files))
@bot.tree.command(name="gerar",description="Central para gerar licenças e códigos")
async def generate(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message("Somente o dono pode gerar licenças.",ephemeral=True);return
    await i.response.send_message(embed=embed(f"{E['gift']}・GERAR","Escolha o tipo de licença ou código."),view=GenerateHub(i.guild_id),ephemeral=True)
@bot.tree.command(name="criararquivo",description="Adiciona um arquivo à biblioteca de entregas")
async def create_file(i:discord.Interaction,nome:str,arquivo:discord.Attachment,descricao:str=""):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message("Somente o dono.",ephemeral=True);return
    cur=store.conn.execute("INSERT INTO files(guild_id,name,description,file_url,created_at) VALUES(?,?,?,?,?)",(i.guild_id,nome,descricao,arquivo.url,datetime.now(timezone.utc).isoformat()));store.conn.commit();await i.response.send_message(f"{E['ok']} Arquivo salvo na biblioteca. ID `{cur.lastrowid}`.",ephemeral=True)
@bot.tree.command(name="arquivos",description="Mostra ou exclui arquivos da biblioteca")
async def files(i:discord.Interaction,excluir_id:Optional[int]=None):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message("Somente o dono.",ephemeral=True);return
    if excluir_id:
        store.conn.execute("UPDATE files SET active=0 WHERE id=? AND guild_id=?",(excluir_id,i.guild_id));store.conn.commit();await i.response.send_message("Arquivo removido da biblioteca.",ephemeral=True);return
    rows=store.conn.execute("SELECT * FROM files WHERE guild_id=? AND active=1 ORDER BY id DESC",(i.guild_id,)).fetchall();text="\n".join(f"`{r['id']}` • **{r['name']}**" for r in rows) or "Nenhum arquivo cadastrado.";await i.response.send_message(embed=embed(f"{E['ticket']}・BIBLIOTECA",text),ephemeral=True)
class SensiModal(discord.ui.Modal,title="Gerar sensi"):
    name=discord.ui.TextInput(label="Seu nome",max_length=60);device=discord.ui.TextInput(label="Modelo do celular / emulador e mouse",max_length=120);level=discord.ui.TextInput(label="Preferência: alta, media ou baixa",default="media",max_length=10);license=discord.ui.TextInput(label="Licença (opcional)",required=False,max_length=10)
    def __init__(self,kind):super().__init__();self.kind=kind
    async def on_submit(self,i):
        cfg=sensi_settings(i.guild_id);code=str(self.license).strip().upper();free=False
        if code:
            row=store.conn.execute("SELECT * FROM licenses WHERE code=? AND guild_id=?",(code,i.guild_id)).fetchone();now=datetime.now(timezone.utc)
            if not row or row["uses_left"]<1 or (row["expires_at"] and datetime.fromisoformat(row["expires_at"])<now) or row["kind"] not in {self.kind,"both"}:await i.response.send_message("Licença inválida, vencida ou não serve para esta sensi.",ephemeral=True);return
            free=True;store.conn.execute("UPDATE licenses SET uses_left=uses_left-1 WHERE code=?",(code,));store.conn.commit()
        cost=cfg["mobile_cost"] if self.kind=="mobile" else cfg["emulator_cost"];wallet=store.wallet(i.guild_id,i.user.id)
        if not free and wallet["coins"]<cost:await i.response.send_message(f"Você precisa de {cost} Coins.",ephemeral=True);return
        prompt=f"Gere uma configuração Free Fire {self.kind} para {self.device}, preferência {self.level}. Use números variados, nunca redondos como 180/190/200. Responda conciso em português com Geral, Ponto Vermelho, 2x, 4x, AWM, Olhadinha, botão e DPI." 
        result=await gemini_sensi(prompt) or local_sensi(str(self.name),str(self.device),str(self.level),self.kind)
        if not free:store.conn.execute("UPDATE wallets SET coins=coins-? WHERE guild_id=? AND user_id=?",(cost,i.guild_id,i.user.id));store.conn.commit()
        await i.response.send_message(embed=embed(f"{E['config']}・SENSI {self.kind.upper()}",result),view=SensiDmView(result),ephemeral=True)
class SensiDmView(discord.ui.View):
    def __init__(self,text):super().__init__(timeout=180);self.text=text
    @discord.ui.button(label="Enviar na DM",emoji=E["pc"],style=discord.ButtonStyle.secondary)
    async def dm(self,i,b):
        try:await i.user.send(embed=embed(f"{E['config']}・SUA SENSI",self.text));await i.response.send_message("Enviado na sua DM.",ephemeral=True)
        except discord.Forbidden:await i.response.send_message("Abra sua DM e tente novamente.",ephemeral=True)
class SensiPanel(discord.ui.View):
    def __init__(self,kind):
        super().__init__(timeout=None);self.kind=kind;self.children[0].custom_id=f"sensi:generate:{kind}"
    @discord.ui.button(label="Gerar sensi",emoji=E["config"],style=discord.ButtonStyle.secondary,custom_id="sensi:generate")
    async def generate(self,i,b):await i.response.send_modal(SensiModal(self.kind))

class SensiChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, field: str):
        super().__init__(placeholder="Selecione o canal", channel_types=[discord.ChannelType.text], min_values=1, max_values=1); self.field=field
    async def callback(self, i):
        sensi_settings(i.guild_id)
        store.conn.execute(f"UPDATE sensi_config SET {self.field}=? WHERE guild_id=?", (self.values[0].id, i.guild_id)); store.conn.commit()
        await i.response.send_message(f"{E['ok']} Canal salvo: {self.values[0].mention}.", ephemeral=True)

class SensiAppearanceModal(discord.ui.Modal, title="Banners e preços da Sensi"):
    mobile_cost=discord.ui.TextInput(label="Custo Mobile em Coins", default="100", max_length=6)
    emulator_cost=discord.ui.TextInput(label="Custo Emulador em Coins", default="100", max_length=6)
    mobile_banner=discord.ui.TextInput(label="Banner Mobile (PNG 680x240 recomendado)", required=False, max_length=400)
    emulator_banner=discord.ui.TextInput(label="Banner Emulador (PNG 680x240 recomendado)", required=False, max_length=400)
    def __init__(self, cfg: sqlite3.Row):
        super().__init__()
        self.mobile_cost.default = str(cfg["mobile_cost"])
        self.emulator_cost.default = str(cfg["emulator_cost"])
        self.mobile_banner.default = cfg["mobile_banner"] or ""
        self.emulator_banner.default = cfg["emulator_banner"] or ""
    async def on_submit(self, i):
        try: mobile=max(0,min(100000,int(str(self.mobile_cost)))); emulator=max(0,min(100000,int(str(self.emulator_cost))))
        except ValueError: await i.response.send_message(f"{E['error']} Os custos precisam ser números válidos.", ephemeral=True); return
        sensi_settings(i.guild_id)
        store.conn.execute("UPDATE sensi_config SET mobile_cost=?,emulator_cost=?,mobile_banner=?,emulator_banner=? WHERE guild_id=?", (mobile,emulator,str(self.mobile_banner).strip() or None,str(self.emulator_banner).strip() or None,i.guild_id));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Preços e banners salvos.",ephemeral=True)
    async def on_error(self, interaction: discord.Interaction, error: Exception):
        print(f"Erro no modal de Sensi: {error!r}")
        if not interaction.response.is_done():
            await interaction.response.send_message(f"{E['error']} Não foi possível salvar. Tente novamente; o erro foi registrado no Console.",ephemeral=True)

class SensiConfigView(discord.ui.View):
    def __init__(self): super().__init__(timeout=300)
    @discord.ui.button(label="Canal Mobile", emoji=E["pc"], style=discord.ButtonStyle.secondary)
    async def mobile_channel(self,i,b): await i.response.send_message("Selecione o canal do painel Mobile.",view=OneSelectView(SensiChannelSelect("mobile_channel")),ephemeral=True)
    @discord.ui.button(label="Canal Emulador", emoji=E["emulator"], style=discord.ButtonStyle.secondary)
    async def emulator_channel(self,i,b): await i.response.send_message("Selecione o canal do painel Emulador.",view=OneSelectView(SensiChannelSelect("emulator_channel")),ephemeral=True)
    @discord.ui.button(label="Preços e banners", emoji=E["edit"], style=discord.ButtonStyle.secondary)
    async def appearance(self,i,b):
        await i.response.send_modal(SensiAppearanceModal(sensi_settings(i.guild_id)))
    @discord.ui.button(label="Enviar painéis", emoji=E["add"], style=discord.ButtonStyle.success)
    async def send(self,i,b):
        await i.response.defer(ephemeral=True)
        cfg=sensi_settings(i.guild_id); mobile=i.guild.get_channel(cfg["mobile_channel"]); emu=i.guild.get_channel(cfg["emulator_channel"])
        if not isinstance(mobile,discord.TextChannel) or not isinstance(emu,discord.TextChannel): await i.followup.send(f"{E['error']} Selecione os dois canais antes de enviar.",ephemeral=True);return
        mobile_card=with_banner(embed(f"{E['pc']}・GERAR SENSI MOBILE",f"{E['coins']} Use uma licença ou gere por **{cfg['mobile_cost']} Coins**.\n{E['lock']} O resultado é privado e só você verá."),cfg["mobile_banner"])
        emu_card=with_banner(embed(f"{E['emulator']}・GERAR SENSI EMULADOR",f"{E['coins']} Use uma licença ou gere por **{cfg['emulator_cost']} Coins**.\n{E['lock']} O resultado é privado e só você verá."),cfg["emulator_banner"])
        await mobile.send(embed=mobile_card,view=SensiPanel("mobile"));await emu.send(embed=emu_card,view=SensiPanel("emulator"))
        await i.followup.send(f"{E['ok']} Painéis de Sensi enviados.",ephemeral=True)
    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item):
        print(f"Erro em botão de configuração Sensi ({getattr(item, 'label', 'item')}): {error!r}")
        if not interaction.response.is_done():
            await interaction.response.send_message(f"{E['error']} Este botão não conseguiu concluir a ação. Abra o Console do Railway; o erro foi registrado.",ephemeral=True)
        else:
            await interaction.followup.send(f"{E['error']} Não foi possível concluir esta ação. O erro foi registrado no Console.",ephemeral=True)

@bot.tree.command(name="configsensi",description="Central privada para configurar a Sensi")
async def config_sensi(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    cfg=sensi_settings(i.guild_id)
    await i.response.send_message(embed=embed(f"{E['config']}・CONFIGURAR SENSI", f"{E['pc']} Mobile: {'configurado' if cfg['mobile_channel'] else 'não definido'}\n{E['emulator']} Emulador: {'configurado' if cfg['emulator_channel'] else 'não definido'}\n\nTudo é configurado por botões; não há campos na barra de comando."), view=SensiConfigView(), ephemeral=True)

@bot.tree.command(name="daily",description="Resgata moedas diárias")
async def daily(i:discord.Interaction):
    w=store.wallet(i.guild_id,i.user.id);today=datetime.now(timezone.utc).date().isoformat()
    if w["last_daily"]==today: await i.response.send_message("Você já resgatou hoje.",ephemeral=True);return
    store.conn.execute("UPDATE wallets SET last_daily=?,coins=coins+100,xp=xp+50 WHERE guild_id=? AND user_id=?",(today,i.guild_id,i.user.id));store.conn.commit();await i.response.send_message(f"{E['ok']} +100 Coins e +50 XP.",ephemeral=True)
@bot.tree.command(name="perfil",description="Mostra seu perfil")
async def profile(i:discord.Interaction,usuario:Optional[discord.Member]=None):
    u=usuario or i.user;w=store.wallet(i.guild_id,u.id);await i.response.send_message(embed=embed(f"{E['trophy']}・PERFIL",f"{u.mention}\n{E['gift']} Coins: **{w['coins']}**\n{E['trophy']} XP: **{w['xp']}**"))
@bot.tree.command(name="ranking",description="Ranking de XP")
async def ranking(i:discord.Interaction):
    rows=store.conn.execute("SELECT user_id,xp FROM wallets WHERE guild_id=? ORDER BY xp DESC LIMIT 10",(i.guild_id,)).fetchall();text="\n".join(f"**{n}.** <@{r['user_id']}> — {r['xp']} XP" for n,r in enumerate(rows,1)) or "Sem dados.";await i.response.send_message(embed=embed(f"{E['trophy']}・RANKING",text))
@bot.tree.command(name="missoes",description="Mostra missões da comunidade")
async def missions(i:discord.Interaction): await i.response.send_message(embed=embed(f"{E['gift']}・MISSÕES",f"{E['clock']} Entre diariamente: use `/daily`.\n{E['room']} Fique em call: ganha 1 Coin e 1 XP por minuto.\n{E['gift']} Resgate conteúdo de vídeo: +50 Coins e +50 XP.\n{E['gift']} Participe de evento: +25 Coins e +40 XP."),ephemeral=True)
@bot.tree.command(name="adicionarproduto",description="Adiciona item à loja de Coins")
async def add_product(i:discord.Interaction,nome:str,custo:app_commands.Range[int,1,100000],link_entrega:str):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message("Somente o dono.",ephemeral=True);return
    cur=store.conn.execute("INSERT INTO products(guild_id,name,cost,file_url) VALUES(?,?,?,?)",(i.guild_id,nome,custo,link_entrega));store.conn.commit();await i.response.send_message(f"{E['ok']} Produto criado. ID: `{cur.lastrowid}`",ephemeral=True)
@bot.tree.command(name="loja",description="Mostra a loja de Coins")
async def shop(i:discord.Interaction):
    rows=store.conn.execute("SELECT * FROM products WHERE guild_id=? AND active=1 ORDER BY cost",(i.guild_id,)).fetchall()
    text="\n".join(f"`{r['id']}` • **{r['name']}** — {r['cost']} Coins" for r in rows) or "A loja ainda não possui produtos."
    await i.response.send_message(embed=embed(f"{E['gift']}・LOJA",text+"\n\nUse `/comprar produto_id` para resgatar."),ephemeral=True)
@bot.tree.command(name="comprar",description="Compra produto usando Coins")
async def buy(i:discord.Interaction,produto_id:int):
    product=store.conn.execute("SELECT * FROM products WHERE id=? AND guild_id=? AND active=1",(produto_id,i.guild_id)).fetchone();wallet=store.wallet(i.guild_id,i.user.id)
    if not product: await i.response.send_message("Produto não encontrado.",ephemeral=True);return
    if wallet["coins"]<product["cost"]: await i.response.send_message("Você não tem Coins suficientes.",ephemeral=True);return
    try: await i.user.send(embed=embed(f"{E['gift']}・COMPRA APROVADA",f"**{product['name']}**\n\n{product['file_url']}"))
    except discord.Forbidden: await i.response.send_message("Abra sua DM e tente novamente; as Coins não foram descontadas.",ephemeral=True);return
    store.conn.execute("UPDATE wallets SET coins=coins-? WHERE guild_id=? AND user_id=?",(product["cost"],i.guild_id,i.user.id));store.conn.commit();await i.response.send_message(f"{E['ok']} Compra enviada na sua DM.",ephemeral=True)

class EventCreateModal(discord.ui.Modal,title="Criar evento"):
    name=discord.ui.TextInput(label="Nome do evento",max_length=100)
    prize=discord.ui.TextInput(label="Prêmio",max_length=150)
    details=discord.ui.TextInput(label="Descrição, data e horário",style=discord.TextStyle.paragraph,max_length=900)
    config=discord.ui.TextInput(label="Modo e equipe: BR/CS | 1, 2, 3 ou 4",default="BR | 4",max_length=20)
    capacity=discord.ui.TextInput(label="Quantidade total de jogadores",default="48",max_length=3)
    async def on_submit(self,i):
        try:capacity=max(1,min(500,int(str(self.capacity))));mode,size=[x.strip() for x in str(self.config).split("|",1)];size=max(1,min(4,int(size)));mode=mode.upper()
        except (ValueError,IndexError):await i.response.send_message(f"{E['error']} Use, por exemplo: `BR | 4` ou `CS | 4`.",ephemeral=True);return
        if mode=="CS":capacity=8
        cur=store.conn.execute("INSERT INTO events(guild_id,name,description,prize,starts_at,capacity,mode,team_size) VALUES(?,?,?,?,?,?,?,?)",(i.guild_id,str(self.name),str(self.details),str(self.prize),str(self.details),capacity,mode,size));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Evento criado como rascunho. Use **Publicar último evento** no painel quando estiver pronto.",ephemeral=True)

class EventConfigSelect(discord.ui.ChannelSelect):
    def __init__(self,field:str,category:bool=False):super().__init__(placeholder="Selecione",channel_types=[discord.ChannelType.category] if category else [discord.ChannelType.text],min_values=1,max_values=1);self.field=field
    async def callback(self,i):
        store.conn.execute("INSERT OR IGNORE INTO event_settings(guild_id) VALUES(?)",(i.guild_id,));store.conn.execute(f"UPDATE event_settings SET {self.field}=? WHERE guild_id=?",(self.values[0].id,i.guild_id));store.conn.commit();await i.response.send_message(f"{E['ok']} Configuração salva.",ephemeral=True)

class EventConfigView(discord.ui.View):
    def __init__(self):super().__init__(timeout=300)
    @discord.ui.button(label="Canal do evento",emoji=E["ticket"],style=discord.ButtonStyle.secondary)
    async def channel(self,i,b):await i.response.send_message("Selecione o canal dos painéis de evento.",view=OneSelectView(EventConfigSelect("event_channel")),ephemeral=True)
    @discord.ui.button(label="Categoria das equipes",emoji=E["lock"],style=discord.ButtonStyle.secondary)
    async def teams(self,i,b):await i.response.send_message("Selecione a categoria privada dos canais de equipe.",view=OneSelectView(EventConfigSelect("team_category",True)),ephemeral=True)
    @discord.ui.button(label="Criar evento",emoji=E["add"],style=discord.ButtonStyle.success)
    async def create(self,i,b):await i.response.send_modal(EventCreateModal())
    @discord.ui.button(label="Publicar último evento",emoji=E["gift"],style=discord.ButtonStyle.success)
    async def publish(self,i,b):
        cfg=store.conn.execute("SELECT * FROM event_settings WHERE guild_id=?",(i.guild_id,)).fetchone();channel=i.guild.get_channel(cfg["event_channel"]) if cfg else None
        e=store.conn.execute("SELECT * FROM events WHERE guild_id=? AND status='draft' ORDER BY id DESC LIMIT 1",(i.guild_id,)).fetchone()
        if not e or not isinstance(channel,discord.TextChannel):await i.response.send_message(f"{E['error']} Crie um evento e selecione o canal primeiro.",ephemeral=True);return
        store.conn.execute("UPDATE events SET status='open' WHERE id=?",(e["id"],));store.conn.commit()
        em=embed(f"{E['gift']}・{e['name'].upper()}",f"{e['description']}\n\n{E['trophy']} Prêmio: **{e['prize']}**\n{E['staff']} Modo: **{e['mode']}** • Equipes de **{e['team_size']}**\n{E['clock']} Vagas: **0/{e['capacity']}**")
        msg=await channel.send(embed=em,view=EventJoinView(e["id"]));store.conn.execute("UPDATE events SET channel_id=?,message_id=? WHERE id=?",(channel.id,msg.id,e["id"]));store.conn.commit();await i.response.send_message(f"{E['ok']} Evento publicado em {channel.mention}.",ephemeral=True)

@bot.tree.command(name="configeventos",description="Central privada de eventos e equipes")
async def config_events(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    await i.response.send_message(embed=embed(f"{E['trophy']}・CONFIGURAR EVENTOS", "Configure o canal, categoria privada de equipes, crie o evento e publique o painel.\n\nBR usa a capacidade escolhida; CS fica limitado a 8 jogadores."),view=EventConfigView(),ephemeral=True)

class CallAppearanceModal(discord.ui.Modal, title="Aparência e limites das calls"):
    minutes=discord.ui.TextInput(label="Tempo máximo em minutos",default="60",max_length=3)
    title_input=discord.ui.TextInput(label="Título",default="CRIE SUA CALL",max_length=80)
    text_input=discord.ui.TextInput(label="Texto",default="Escolha o limite de participantes e confirme a criação.",style=discord.TextStyle.paragraph,max_length=500)
    banner=discord.ui.TextInput(label="Link do banner PNG (680x240 recomendado)",required=False,max_length=400)
    async def on_submit(self,i):
        try: minutes=max(10,min(180,int(str(self.minutes))))
        except ValueError: await i.response.send_message(f"{E['error']} Informe um tempo entre 10 e 180 minutos.",ephemeral=True);return
        store.conn.execute("UPDATE settings SET call_minutes=?,call_title=?,call_text=?,call_banner=? WHERE guild_id=?",(minutes,str(self.title_input),str(self.text_input),str(self.banner).strip() or None,i.guild_id));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Aparência e limite de tempo salvos.",ephemeral=True)

class CallConfigView(discord.ui.View):
    def __init__(self):super().__init__(timeout=300)
    @discord.ui.button(label="Canal do painel",emoji=E["room"],style=discord.ButtonStyle.secondary)
    async def panel_channel(self,i,b):await i.response.send_message("Selecione o canal onde o painel público será enviado.",view=OneSelectView(ChannelSelect("call_panel_channel")),ephemeral=True)
    @discord.ui.button(label="Categoria das calls",emoji=E["lock"],style=discord.ButtonStyle.secondary)
    async def category(self,i,b):await i.response.send_message("Selecione a categoria onde as calls temporárias serão criadas.",view=OneSelectView(ChannelSelect("call_category",category=True)),ephemeral=True)
    @discord.ui.button(label="Editar banner e limite",emoji=E["edit"],style=discord.ButtonStyle.secondary)
    async def appearance(self,i,b):
        s=store.settings(i.guild_id);modal=CallAppearanceModal();modal.minutes.default=str(s["call_minutes"]);modal.title_input.default=s["call_title"] or "CRIE SUA CALL";modal.text_input.default=s["call_text"] or "Escolha o limite de participantes e confirme a criação.";modal.banner.default=s["call_banner"] or "";await i.response.send_modal(modal)
    @discord.ui.button(label="Enviar painel",emoji=E["add"],style=discord.ButtonStyle.success)
    async def send(self,i,b):
        s=store.settings(i.guild_id);channel=i.guild.get_channel(s["call_panel_channel"])
        if not isinstance(channel,discord.TextChannel):await i.response.send_message(f"{E['error']} Selecione o canal do painel primeiro.",ephemeral=True);return
        card=with_banner(embed(f"{E['room']}・{s['call_title'] or 'CRIE SUA CALL'}",f"{E['clock']} {s['call_text'] or 'Escolha o limite de participantes e confirme a criação.'}\n{E['lock']} Calls vazias ou com tempo esgotado são removidas automaticamente."),s["call_banner"])
        await channel.send(embed=card,view=CallPanel());await i.response.send_message(f"{E['ok']} Painel enviado em {channel.mention}.",ephemeral=True)

@bot.tree.command(name="configcalls",description="Central privada para configurar calls")
async def config_calls(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user): await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    await i.response.send_message(embed=embed(f"{E['room']}・CONFIGURAR CALLS", "Defina canal, categoria privada, banner 680x240, texto e tempo máximo. Depois envie o painel."),view=CallConfigView(),ephemeral=True)

# ── Segurança, advertências e denúncias da IA ────────────────────────────────
class SecurityChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, field: str, prompt: str):
        super().__init__(placeholder=prompt, channel_types=[discord.ChannelType.text], min_values=1, max_values=1); self.field=field
    async def callback(self, i):
        security_settings(i.guild_id)
        store.conn.execute(f"UPDATE security_config SET {self.field}=? WHERE guild_id=?", (self.values[0].id, i.guild_id));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Canal salvo: {self.values[0].mention}.",ephemeral=True)

class StaffLimitsModal(discord.ui.Modal, title="Limites de punição automática"):
    timeout_at=discord.ui.TextInput(label="Avisos para castigo",default="3",max_length=2)
    timeout_minutes=discord.ui.TextInput(label="Duração do castigo em minutos",default="60",max_length=4)
    ban_at=discord.ui.TextInput(label="Avisos para banimento permanente",default="10",max_length=2)
    async def on_submit(self,i):
        try:
            timeout_at=max(1,min(50,int(str(self.timeout_at))));minutes=max(1,min(40320,int(str(self.timeout_minutes))));ban_at=max(timeout_at+1,min(100,int(str(self.ban_at))))
        except ValueError: await i.response.send_message(f"{E['error']} Use somente números válidos.",ephemeral=True);return
        security_settings(i.guild_id);store.conn.execute("UPDATE security_config SET warn_timeout_at=?,warn_timeout_minutes=?,warn_ban_at=? WHERE guild_id=?",(timeout_at,minutes,ban_at,i.guild_id));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Limites atualizados: castigo no aviso **{timeout_at}** e banimento no aviso **{ban_at}**.",ephemeral=True)

class BlockedWordModal(discord.ui.Modal, title="Adicionar palavra bloqueada"):
    word=discord.ui.TextInput(label="Palavra ou expressão",max_length=120)
    async def on_submit(self,i):
        value=" ".join(str(self.word).lower().split())
        try: store.conn.execute("INSERT INTO blocked_words(guild_id,word,created_by,created_at) VALUES(?,?,?,?)",(i.guild_id,value,i.user.id,datetime.now(timezone.utc).isoformat()));store.conn.commit()
        except sqlite3.IntegrityError: await i.response.send_message(f"{E['error']} Esta palavra já está na lista.",ephemeral=True);return
        await i.response.send_message(f"{E['ok']} Palavra bloqueada adicionada.",ephemeral=True)

class RemoveBlockedWordModal(discord.ui.Modal, title="Remover palavra bloqueada"):
    word=discord.ui.TextInput(label="Palavra ou expressão exata",max_length=120)
    async def on_submit(self,i):
        value=" ".join(str(self.word).lower().split())
        cur=store.conn.execute("DELETE FROM blocked_words WHERE guild_id=? AND word=?",(i.guild_id,value));store.conn.commit()
        await i.response.send_message(f"{E['ok']} Palavra removida." if cur.rowcount else f"{E['error']} Palavra não encontrada.",ephemeral=True)

class BlockedWordListView(discord.ui.View):
    def __init__(self):super().__init__(timeout=120)
    @discord.ui.button(label="Remover palavra",emoji=E["remove"],style=discord.ButtonStyle.danger)
    async def remove(self,i,b):await i.response.send_modal(RemoveBlockedWordModal())

async def send_warning_dm(member: discord.Member, reason: str, total: int, config: sqlite3.Row, action: str) -> bool:
    if not config["dm_enabled"]: return False
    text=(f"{E['alert']} **NOTIFICAÇÃO DISCIPLINAR**\n\n"
          f"Prezado(a) membro, foi registrada uma advertência em sua conta por conduta incompatível com as diretrizes da comunidade.\n\n"
          f"{E['edit']} **Ocorrência registrada:** {reason}\n"
          f"{E['staff']} **Advertências acumuladas:** **{total} de {config['warn_ban_at']}**\n\n"
          f"Esta notificação possui caráter disciplinar. A reincidência poderá resultar em restrições temporárias ou desligamento permanente da comunidade.\n\n"
          f"{E['block']} **Situação atual:** {action}\n"
          f"Ao alcançar **{config['warn_ban_at']} advertências**, sua permanência no servidor será encerrada por banimento automático.\n\n"
          f"{E['staff']} **EQUIPE DE MODERAÇÃO**")
    try: await member.send(embed=embed(f"{E['alert']}・NOTIFICAÇÃO DISCIPLINAR",text));return True
    except discord.Forbidden:return False

async def apply_warning(guild: discord.Guild, target: discord.Member, moderator: discord.Member, reason: str, evidence: str="") -> tuple[int,str]:
    store.conn.execute("INSERT INTO moderation_warnings(guild_id,user_id,staff_id,reason,evidence,created_at) VALUES(?,?,?,?,?,?)",(guild.id,target.id,moderator.id,reason,evidence,datetime.now(timezone.utc).isoformat()));store.conn.commit()
    total=active_warning_count(guild.id,target.id);config=security_settings(guild.id);action="Advertência registrada"
    if total>=config["warn_ban_at"]:
        try:
            await guild.ban(target,reason=f"Limite de advertências atingido ({total}/{config['warn_ban_at']})")
            action="Banimento permanente aplicado"
        except discord.Forbidden: action="Limite de banimento atingido, mas o bot não possui permissão/hierarquia para banir"
    elif total>=config["warn_timeout_at"]:
        try:
            await target.timeout(timedelta(minutes=config["warn_timeout_minutes"]),reason=f"Advertências acumuladas: {total}")
            action=f"Castigo de {config['warn_timeout_minutes']} minuto(s) aplicado"
        except discord.Forbidden: action="Limite de castigo atingido, mas o bot não possui permissão/hierarquia para aplicar castigo"
    await send_warning_dm(target,reason,total,config,action)
    await moderation_log(guild,embed(f"{E['alert']}・REGISTRO DISCIPLINAR",f"{E['user']} Membro: {target.mention} (`{target.id}`)\n{E['staff']} Responsável: {moderator.mention}\n{E['edit']} Motivo: {reason}\n{E['clock']} Total: **{total}/{config['warn_ban_at']}**\n{E['block']} Medida: **{action}**"))
    return total,action

class WarningReasonModal(discord.ui.Modal, title="Registrar advertência"):
    reason=discord.ui.TextInput(label="Motivo / observação",style=discord.TextStyle.paragraph,max_length=800)
    evidence=discord.ui.TextInput(label="Link da prova (opcional)",required=False,max_length=400)
    def __init__(self,target_id:int):super().__init__();self.target_id=target_id
    async def on_submit(self,i):
        target=i.guild.get_member(self.target_id)
        if not target:await i.response.send_message(f"{E['error']} Membro não encontrado no servidor.",ephemeral=True);return
        total,action=await apply_warning(i.guild,target,i.user,str(self.reason),str(self.evidence))
        await i.response.send_message(f"{E['ok']} Advertência registrada para {target.mention}. Total: **{total}**.\n{E['block']} {action}.",ephemeral=True)

class ModerationMemberSelect(discord.ui.UserSelect):
    def __init__(self,mode:str):super().__init__(placeholder="Selecione o membro",min_values=1,max_values=1);self.mode=mode
    async def callback(self,i):
        target=self.values[0]
        if self.mode=="warn": await i.response.send_modal(WarningReasonModal(target.id));return
        rows=store.conn.execute("SELECT * FROM moderation_warnings WHERE guild_id=? AND user_id=? AND active=1 ORDER BY id DESC",(i.guild_id,target.id)).fetchall()
        text="\n".join(f"`#{r['id']}` • {r['reason']} — <@{r['staff_id']}>" for r in rows) or "Nenhuma advertência ativa."
        await i.response.send_message(embed=embed(f"{E['alert']}・HISTÓRICO DISCIPLINAR",f"{target.mention}\n\n{text}"),ephemeral=True)

class ModerationMemberView(discord.ui.View):
    def __init__(self,mode:str):super().__init__(timeout=120);self.add_item(ModerationMemberSelect(mode))

class StaffPanelView(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label="Adicionar aviso",emoji=E["alert"],style=discord.ButtonStyle.danger,custom_id="staff:warn")
    async def warn(self,i,b):
        if not isinstance(i.user,discord.Member) or not staff(i.user):await i.response.send_message(f"{E['block']} Apenas a equipe pode registrar advertências.",ephemeral=True);return
        await i.response.send_message("Selecione o membro que receberá a advertência.",view=ModerationMemberView("warn"),ephemeral=True)
    @discord.ui.button(label="Ver histórico",emoji=E["refresh"],style=discord.ButtonStyle.secondary,custom_id="staff:history")
    async def history(self,i,b):
        if not isinstance(i.user,discord.Member) or not staff(i.user):await i.response.send_message(f"{E['block']} Apenas a equipe.",ephemeral=True);return
        await i.response.send_message("Selecione o membro para consultar o histórico.",view=ModerationMemberView("history"),ephemeral=True)

class StaffConfigView(discord.ui.View):
    def __init__(self):super().__init__(timeout=300)
    @discord.ui.button(label="Canal do painel",emoji=E["staff"],style=discord.ButtonStyle.secondary)
    async def panel(self,i,b):await i.response.send_message("Selecione o canal privado onde ficará a Central de Moderação.",view=OneSelectView(SecurityChannelSelect("staff_panel_channel","Canal da central")),ephemeral=True)
    @discord.ui.button(label="Canal de logs",emoji=E["alert"],style=discord.ButtonStyle.secondary)
    async def logs(self,i,b):await i.response.send_message("Selecione o canal privado dos logs de moderação.",view=OneSelectView(SecurityChannelSelect("moderation_logs_channel","Canal de logs")),ephemeral=True)
    @discord.ui.button(label="Limites de punição",emoji=E["edit"],style=discord.ButtonStyle.secondary)
    async def limits(self,i,b):await i.response.send_modal(StaffLimitsModal())
    @discord.ui.button(label="Palavras bloqueadas",emoji=E["block"],style=discord.ButtonStyle.secondary)
    async def words(self,i,b):await i.response.send_modal(BlockedWordModal())
    @discord.ui.button(label="Ver / remover palavras",emoji=E["refresh"],style=discord.ButtonStyle.secondary)
    async def words_list(self,i,b):
        rows=store.conn.execute("SELECT word FROM blocked_words WHERE guild_id=? ORDER BY word LIMIT 80",(i.guild_id,)).fetchall()
        text="\n".join(f"• `{row['word']}`" for row in rows) or "Nenhuma palavra bloqueada configurada."
        await i.response.send_message(embed=embed(f"{E['block']}・PALAVRAS BLOQUEADAS",text),view=BlockedWordListView(),ephemeral=True)
    @discord.ui.button(label="Modo emergência",emoji=E["alert"],style=discord.ButtonStyle.danger)
    async def emergency(self,i,b):
        security_settings(i.guild_id);store.conn.execute("UPDATE security_config SET emergency_enabled=1-emergency_enabled WHERE guild_id=?",(i.guild_id,));store.conn.commit();enabled=security_settings(i.guild_id)["emergency_enabled"]
        await i.response.send_message(f"{E['ok']} Modo emergência {'ativado' if enabled else 'desativado'}.",ephemeral=True)
    @discord.ui.button(label="Enviar painel staff",emoji=E["add"],style=discord.ButtonStyle.success)
    async def send(self,i,b):
        channel=i.guild.get_channel(security_settings(i.guild_id)["staff_panel_channel"])
        if not isinstance(channel,discord.TextChannel):await i.response.send_message(f"{E['error']} Selecione o canal do painel primeiro.",ephemeral=True);return
        await channel.send(embed=embed(f"{E['staff']}・CENTRAL DE MODERAÇÃO",f"{E['alert']} Registre advertências e consulte históricos.\n{E['lock']} Uso restrito à equipe autorizada."),view=StaffPanelView())
        await i.response.send_message(f"{E['ok']} Painel enviado em {channel.mention}.",ephemeral=True)

@bot.tree.command(name="configpainelstaff",description="Central privada de moderação e segurança")
async def config_staff_panel(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    s=security_settings(i.guild_id)
    await i.response.send_message(embed=embed(f"{E['staff']}・CONFIGURAR MODERAÇÃO",f"{E['alert']} Castigo: no aviso **{s['warn_timeout_at']}**.\n{E['block']} Banimento: no aviso **{s['warn_ban_at']}**.\n\nConfigure logs, palavras bloqueadas e o painel da equipe."),view=StaffConfigView(),ephemeral=True)

@bot.tree.command(name="painelstaff",description="Envia a Central de Moderação configurada")
async def staff_panel(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    channel=i.guild.get_channel(security_settings(i.guild_id)["staff_panel_channel"])
    if not isinstance(channel,discord.TextChannel):await i.response.send_message(f"{E['error']} Configure o canal pelo `/configpainelstaff` primeiro.",ephemeral=True);return
    await channel.send(embed=embed(f"{E['staff']}・CENTRAL DE MODERAÇÃO",f"{E['alert']} Registre advertências e consulte históricos.\n{E['lock']} Uso restrito à equipe autorizada."),view=StaffPanelView())
    await i.response.send_message(f"{E['ok']} Painel enviado em {channel.mention}.",ephemeral=True)

class AIReportView(discord.ui.View):
    def __init__(self, report_id:int, message_url:str):
        super().__init__(timeout=None);self.report_id=report_id
        self.add_item(discord.ui.Button(label="Ver mensagem",emoji=E["verificar"] if "verificar" in E else None,url=message_url))
        summary=discord.ui.Button(label="Ver resumo da IA",emoji=E["pc"],style=discord.ButtonStyle.secondary,custom_id=f"ai:summary:{report_id}")
        punish=discord.ui.Button(label="Castigar",emoji=E["block"],style=discord.ButtonStyle.danger,custom_id=f"ai:punish:{report_id}")
        summary.callback=self.show_summary;punish.callback=self.punish;self.add_item(summary);self.add_item(punish)
    async def show_summary(self,i:discord.Interaction):
        if not isinstance(i.user,discord.Member) or not staff(i.user):await i.response.send_message(f"{E['block']} Apenas a equipe pode ver este resumo.",ephemeral=True);return
        report=store.conn.execute("SELECT * FROM ai_reports WHERE id=?",(self.report_id,)).fetchone()
        if not report:await i.response.send_message(f"{E['error']} Denúncia não encontrada.",ephemeral=True);return
        summary=report["summary"]
        if not summary:
            channel=i.guild.get_channel(report["channel_id"]);context=report["content"]
            if isinstance(channel,discord.TextChannel):
                try:
                    messages=[m async for m in channel.history(limit=15,around=discord.Object(id=report["message_id"]))]
                    context="\n".join(f"{m.author.display_name}: {m.content}" for m in reversed(messages) if not m.author.bot)[:6000]
                except discord.HTTPException:pass
            prompt=("Analise esta conversa do Discord para a moderação. Resuma em português, de forma objetiva: participantes, quem dirigiu possível ofensa a quem, trechos relevantes e gravidade (baixa/média/alta). Não invente fatos e não recomende banimento automático.\n\n"+context)
            summary=await gemini_sensi(prompt) or "A IA está indisponível. Consulte a mensagem original antes de decidir qualquer punição."
            store.conn.execute("UPDATE ai_reports SET summary=? WHERE id=?",(summary,self.report_id));store.conn.commit()
        await i.response.send_message(embed=embed(f"{E['alert']}・RESUMO DA IA",summary),ephemeral=True)
    async def punish(self,i:discord.Interaction):
        if not isinstance(i.user,discord.Member) or not staff(i.user):await i.response.send_message(f"{E['block']} Apenas a equipe pode aplicar castigo.",ephemeral=True);return
        report=store.conn.execute("SELECT * FROM ai_reports WHERE id=?",(self.report_id,)).fetchone();target=i.guild.get_member(report["author_id"]) if report else None
        if not target:await i.response.send_message(f"{E['error']} Membro não encontrado. Consulte a mensagem original.",ephemeral=True);return
        await i.response.send_modal(AIPunishModal(target.id,self.report_id))

class AIPunishModal(discord.ui.Modal,title="Aplicar castigo pela denúncia"):
    minutes=discord.ui.TextInput(label="Duração do castigo em minutos",default="60",max_length=4)
    reason=discord.ui.TextInput(label="Motivo",default="Conduta inadequada identificada em análise da moderação.",style=discord.TextStyle.paragraph,max_length=800)
    def __init__(self,target_id:int,report_id:int):super().__init__();self.target_id=target_id;self.report_id=report_id
    async def on_submit(self,i):
        try: minutes=max(1,min(40320,int(str(self.minutes))))
        except ValueError:await i.response.send_message(f"{E['error']} Informe uma duração válida.",ephemeral=True);return
        target=i.guild.get_member(self.target_id)
        if not target:await i.response.send_message(f"{E['error']} Membro não encontrado.",ephemeral=True);return
        try:await target.timeout(timedelta(minutes=minutes),reason=str(self.reason));action=f"Castigo de {minutes} minuto(s) aplicado"
        except discord.Forbidden:await i.response.send_message(f"{E['error']} O bot não consegue castigar este membro. Verifique permissões e hierarquia.",ephemeral=True);return
        await moderation_log(i.guild,embed(f"{E['alert']}・CASTIGO POR DENÚNCIA DA IA",f"{E['user']} Membro: {target.mention}\n{E['staff']} Responsável: {i.user.mention}\n{E['clock']} Duração: {minutes} minuto(s)\n{E['edit']} Motivo: {self.reason}"))
        try:await target.send(embed=embed(f"{E['block']}・RESTRIÇÃO APLICADA",f"Em razão de uma análise da moderação, foi aplicada uma restrição temporária à sua conta.\n\n{E['clock']} Duração: **{minutes} minuto(s)**\n{E['edit']} Motivo: {self.reason}\n\nA medida possui finalidade corretiva e novas infrações poderão resultar em penalidades mais severas."))
        except discord.Forbidden:pass
        await i.response.send_message(f"{E['ok']} {action}.",ephemeral=True)

class AIConfigView(discord.ui.View):
    def __init__(self):super().__init__(timeout=300)
    @discord.ui.button(label="Canal observado",emoji=E["pc"],style=discord.ButtonStyle.secondary)
    async def observed(self,i,b):await i.response.send_message("Selecione o canal que a IA observará, como #chat-geral.",view=OneSelectView(SecurityChannelSelect("ai_channel","Canal observado")),ephemeral=True)
    @discord.ui.button(label="Canal de denúncias",emoji=E["alert"],style=discord.ButtonStyle.secondary)
    async def logs(self,i,b):await i.response.send_message("Selecione o canal privado dos logs e denúncias da IA.",view=OneSelectView(SecurityChannelSelect("ai_logs_channel","Canal de denúncias")),ephemeral=True)
    @discord.ui.button(label="Ativar / desligar IA",emoji=E["refresh"],style=discord.ButtonStyle.secondary)
    async def toggle(self,i,b):
        security_settings(i.guild_id);store.conn.execute("UPDATE security_config SET ai_enabled=1-ai_enabled WHERE guild_id=?",(i.guild_id,));store.conn.commit();enabled=security_settings(i.guild_id)["ai_enabled"]
        await i.response.send_message(f"{E['ok']} Observação da IA {'ativada' if enabled else 'desativada'}.",ephemeral=True)

@bot.tree.command(name="configia",description="Central privada para configurar a IA de moderação")
async def config_ai(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not owner(i.user):await i.response.send_message(f"{E['block']} Somente o dono.",ephemeral=True);return
    s=security_settings(i.guild_id)
    await i.response.send_message(embed=embed(f"{E['pc']}・IA DE MODERAÇÃO",f"{E['pc']} Canal observado: {'configurado' if s['ai_channel'] else 'não definido'}\n{E['alert']} Logs de denúncias: {'configurado' if s['ai_logs_channel'] else 'não definido'}\n{E['refresh']} Situação: **{'ativada' if s['ai_enabled'] else 'desativada'}**\n\nA IA apenas sinaliza casos suspeitos; a decisão de castigar é sempre da staff."),view=AIConfigView(),ephemeral=True)

@bot.tree.command(name="regras",description="Envia as diretrizes formais no canal atual")
async def rules(i:discord.Interaction):
    if not isinstance(i.user,discord.Member) or not staff(i.user):await i.response.send_message(f"{E['block']} Apenas a staff pode enviar as regras.",ephemeral=True);return
    card=embed(f"{E['staff']}・DIRETRIZES DA COMUNIDADE",f"{E['alert']} Respeito é obrigatório. Ofensas, discriminação, ameaças, spam, golpes e divulgação não autorizada são proibidos.\n\n{E['ticket']} Utilize tickets para suporte, denúncias e apelações.\n{E['gift']} Códigos e conteúdos são pessoais; tentativa de fraude pode resultar em punição.\n{E['trophy']} Eventos seguem as regras publicadas em seus respectivos painéis.\n\n{E['block']} Advertências podem resultar em castigos e, ao atingir o limite definido pela moderação, em banimento permanente.")
    await i.response.send_message(embed=card)

@bot.tree.command(name="ia",description="Pergunte à IA da comunidade")
async def ai(i:discord.Interaction,pergunta:str):
    key=os.getenv("GEMINI_API_KEY","").strip();model=os.getenv("GEMINI_MODEL","gemini-2.0-flash").strip()
    if not key: await i.response.send_message("IA ainda não configurada pelo dono.",ephemeral=True);return
    await i.response.defer()
    url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url,json={"contents":[{"parts":[{"text":pergunta}]}]}) as resp: data=await resp.json()
        answer=data["candidates"][0]["content"]["parts"][0]["text"][:1900]
        await i.followup.send(embed=embed(f"{E['pc']}・IA",answer))
    except Exception: await i.followup.send("Não consegui responder agora. Confira a chave Gemini e o modelo.")

@bot.event
async def on_message(message:discord.Message):
    if message.author.bot or not message.guild:return
    if not isinstance(message.author,discord.Member): return
    security=security_settings(message.guild.id)
    if not staff(message.author):
        words=[r["word"] for r in store.conn.execute("SELECT word FROM blocked_words WHERE guild_id=?",(message.guild.id,)).fetchall()]
        found=next((word for word in words if word and word.lower() in message.content.lower()),None)
        if found:
            try: await message.delete()
            except discord.HTTPException: pass
            await moderation_log(message.guild,embed(f"{E['block']}・PALAVRA BLOQUEADA",f"{E['user']} Membro: {message.author.mention}\n{E['edit']} Palavra/expressão: `{found}`\n{E['pc']} Canal: {message.channel.mention}\n[Ver mensagem]({message.jump_url})"))
            try: await message.channel.send(f"{E['block']} {message.author.mention}, esta mensagem contém conteúdo bloqueado pelas diretrizes.",delete_after=6)
            except discord.HTTPException:pass
            return
        if security["emergency_enabled"] and (message.attachments or re.search(r"(?:https?://|discord\.gg/|www\.)",message.content,re.I)):
            try: await message.delete();await message.channel.send(f"{E['alert']} {message.author.mention}, o modo de emergência está ativo. Tente novamente mais tarde.",delete_after=6)
            except discord.HTTPException:pass
            return
    if not staff(message.author) and store.settings(message.guild.id)["anti_link"]:
        if re.search(r"(?:https?://|discord\.gg/|www\.)",message.content,re.I):
            try: await message.delete();await message.channel.send(f"{E['block']} {message.author.mention}, links não são permitidos aqui.",delete_after=6)
            except discord.HTTPException: pass
            return
    if security["ai_enabled"] and message.channel.id==security["ai_channel"] and not staff(message.author):
        suspicious=r"\b(otari[oa]|idiota|burro|lixo|fdp|filho da puta|vai se foder|vagabund[oa]|desgra[cç]ad[oa])\b"
        if re.search(suspicious,message.content,re.I):
            try:
                cur=store.conn.execute("INSERT OR IGNORE INTO ai_reports(guild_id,channel_id,message_id,author_id,content,created_at) VALUES(?,?,?,?,?,?)",(message.guild.id,message.channel.id,message.id,message.author.id,message.content[:1800],datetime.now(timezone.utc).isoformat()));store.conn.commit()
                report_id=cur.lastrowid
                logs=message.guild.get_channel(security["ai_logs_channel"])
                if report_id and isinstance(logs,discord.TextChannel):
                    card=embed(f"{E['alert']}・DENÚNCIA IDENTIFICADA",f"{E['user']} Autor: {message.author.mention}\n{E['pc']} Canal: {message.channel.mention}\n{E['edit']} Motivo: possível linguagem ofensiva; análise humana necessária.\n{E['clock']} Horário: <t:{int(message.created_at.timestamp())}:f>")
                    await logs.send(embed=card,view=AIReportView(report_id,message.jump_url))
            except (discord.HTTPException, sqlite3.Error): pass
    store.add_wallet(message.guild.id,message.author.id,xp=1,coins=1);await bot.process_commands(message)
@bot.event
async def on_voice_state_update(member:discord.Member,before:discord.VoiceState,after:discord.VoiceState):
    if before.channel and before.channel.id in [r["channel_id"] for r in store.conn.execute("SELECT channel_id FROM temp_calls").fetchall()] and not before.channel.members:
        store.conn.execute("DELETE FROM temp_calls WHERE channel_id=?",(before.channel.id,));store.conn.commit();await before.channel.delete(reason="Call vazia")
@tasks.loop(minutes=1)
async def clean_calls():
    now=datetime.now(timezone.utc)
    for row in store.conn.execute("SELECT * FROM temp_calls").fetchall():
        guild=bot.get_guild(row["guild_id"]);ch=guild.get_channel(row["channel_id"]) if guild else None
        if not isinstance(ch,discord.VoiceChannel): continue
        age=now-datetime.fromisoformat(row["created_at"])
        if age>=timedelta(minutes=store.settings(guild.id)["call_minutes"]):
            for m in ch.members:
                try: await m.move_to(None,reason="Tempo da call esgotado")
                except discord.HTTPException: pass
            store.conn.execute("DELETE FROM temp_calls WHERE channel_id=?",(ch.id,));store.conn.commit();await ch.delete(reason="Tempo esgotado")
@bot.event
async def on_ready():
    if not clean_calls.is_running():clean_calls.start()
    bot.add_view(TicketOpenView());bot.add_view(TicketControlView());bot.add_view(CallPanel());bot.add_view(SensiPanel("mobile"));bot.add_view(SensiPanel("emulator"));bot.add_view(StaffPanelView());bot.add_view(RedeemPanelView())
    for c in store.conn.execute("SELECT id,video_url FROM contents WHERE active=1 AND message_id IS NOT NULL").fetchall():bot.add_view(ContentView(c["id"],c["video_url"]))
    for e in store.conn.execute("SELECT id FROM events WHERE status='open' AND message_id IS NOT NULL").fetchall():bot.add_view(EventJoinView(e["id"]))
    for report in store.conn.execute("SELECT id,guild_id,channel_id,message_id FROM ai_reports").fetchall():
        bot.add_view(AIReportView(report["id"],f"https://discord.com/channels/{report['guild_id']}/{report['channel_id']}/{report['message_id']}"))
    await bot.tree.sync();print(f"Conectado como {bot.user}")

token=os.getenv("DISCORD_TOKEN","").strip().strip('"').strip("'")
if not token: raise RuntimeError("Configure DISCORD_TOKEN no .env ou Railway")
bot.run(token)
