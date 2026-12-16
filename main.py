import os
import json
import sqlite3
import logging
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("invictus-manager")

TOKEN = os.getenv("DISCORD_TOKEN", "")
GUILD_ID = int(os.getenv("GUILD_ID", "0") or 0)
# O proprietário oficial do servidor é o amigo; o outro ID recebe acesso administrativo ao painel.
EXPECTED_OWNER_ID = 1505752277175238676
AUTHORIZED_PANEL_IDS = {1505752277175238676, 1090797688456482947}
DB_PATH = Path("data/invictus.sqlite3")

IMPORTANT_ROLES = [
    "DONO", "CEO", "DIRETOR", "DIRETOR SS",
    "RESPONSÁVEIS POR ADMs", "RESPONSÁVEIS POR ANALISTAS",
    "DEV", "SUPORTE", "AUXILIAR", "MEDIADOR",
    "ANALISTA MOB", "ANALISTA EMU"
]
CHANNEL_PURPOSES = [
    "candidaturas_adm", "candidaturas_analista", "regras_gerais",
    "regras_analista", "regras_mediador", "anuncios", "boas_vindas",
    "convites", "campanhas", "logs_administrativos", "resgates_invites",
    "invite_rules", "invite_hub", "invite_events",
    "exposed", "black_list", "exposed_revisao", "documentos_adm", "documentos_analista"
]
RULE_CATEGORIES = ["gerais", "adm", "analista", "mediador", "x1", "eventos"]

DB_PATH.parent.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS settings (
 guild_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
 PRIMARY KEY(guild_id,key)
);
CREATE TABLE IF NOT EXISTS role_links (
 guild_id INTEGER NOT NULL, role_id INTEGER NOT NULL, function TEXT NOT NULL,
 access_level TEXT NOT NULL DEFAULT 'none', PRIMARY KEY(guild_id,role_id)
);
CREATE TABLE IF NOT EXISTS channel_links (
 guild_id INTEGER NOT NULL, purpose TEXT NOT NULL, channel_id INTEGER NOT NULL,
 PRIMARY KEY(guild_id,purpose)
);
CREATE TABLE IF NOT EXISTS audit_log (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 actor_id INTEGER NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS published_rules (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 category TEXT NOT NULL, channel_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
 title TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(guild_id,category)
);
CREATE TABLE IF NOT EXISTS applications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 applicant_id INTEGER NOT NULL, kind TEXT NOT NULL, answers TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending', reviewer_id INTEGER,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS panel_owners (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, added_by INTEGER NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(guild_id,user_id)
);
CREATE TABLE IF NOT EXISTS exposed_staff_roles (
 guild_id INTEGER NOT NULL, role_id INTEGER NOT NULL, PRIMARY KEY(guild_id,role_id)
);
CREATE TABLE IF NOT EXISTS exposed_roles (
 guild_id INTEGER NOT NULL, role_id INTEGER NOT NULL,
 PRIMARY KEY(guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS blacklist_roles (
 guild_id INTEGER NOT NULL, role_id INTEGER NOT NULL,
 PRIMARY KEY(guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS exposed_pending (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, actor_id INTEGER NOT NULL,
 player_name TEXT NOT NULL, ff_id TEXT NOT NULL, reason TEXT NOT NULL,
 evidence_url TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', message_id INTEGER,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS exposed_cases (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 actor_id INTEGER NOT NULL, player_name TEXT NOT NULL, ff_id TEXT NOT NULL,
 reason TEXT NOT NULL, evidence_url TEXT NOT NULL, status TEXT NOT NULL,
 message_id INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS blacklist_entries (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 actor_id INTEGER NOT NULL, discord_id TEXT, player_name TEXT NOT NULL,
 ff_id TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
 message_id INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 removed_by INTEGER, removed_at TEXT
);
CREATE TABLE IF NOT EXISTS invite_codes (
 guild_id INTEGER NOT NULL, code TEXT NOT NULL, inviter_id INTEGER,
 uses INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(guild_id, code)
);
CREATE TABLE IF NOT EXISTS invite_joins (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 member_id INTEGER NOT NULL, inviter_id INTEGER, invite_code TEXT,
 joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS managed_publications (
 guild_id INTEGER NOT NULL, purpose TEXT NOT NULL, channel_id INTEGER NOT NULL,
 message_id INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
 color TEXT NOT NULL DEFAULT '#B5121B', footer TEXT NOT NULL DEFAULT 'INVICTUS ESPORTS',
 PRIMARY KEY(guild_id,purpose)
);
CREATE TABLE IF NOT EXISTS invite_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
 title TEXT NOT NULL, body TEXT NOT NULL, channel_id INTEGER NOT NULL,
 message_id INTEGER, active INTEGER NOT NULL DEFAULT 1,
 created_by INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
""")
db.commit()

def setting(guild_id, key):
    row = db.execute("SELECT value FROM settings WHERE guild_id=? AND key=?", (guild_id, key)).fetchone()
    return row["value"] if row else None

def save_setting(guild_id, key, value):
    db.execute(
        "INSERT INTO settings(guild_id,key,value) VALUES(?,?,?) "
        "ON CONFLICT(guild_id,key) DO UPDATE SET value=excluded.value",
        (guild_id, key, str(value))
    )
    db.commit()

def audit(guild_id, actor_id, action, details):
    db.execute("INSERT INTO audit_log(guild_id,actor_id,action,details) VALUES(?,?,?,?)",
               (guild_id, actor_id, action, details))
    db.commit()

def is_owner(interaction):
    if not interaction.guild:
        return False
    if interaction.user.id in AUTHORIZED_PANEL_IDS:
        return True
    row = db.execute("SELECT 1 FROM panel_owners WHERE guild_id=? AND user_id=?", (interaction.guild.id, interaction.user.id)).fetchone()
    return bool(row)

def is_primary_owner(user_id):
    return int(user_id) in AUTHORIZED_PANEL_IDS

def is_exposed_staff(member):
    if is_owner_for_member(member):
        return True
    rows = db.execute("SELECT role_id FROM exposed_staff_roles WHERE guild_id=?", (member.guild.id,)).fetchall()
    allowed = {int(r['role_id']) for r in rows}
    return any(role.id in allowed for role in member.roles)

def is_owner_for_member(member):
    if member.id in AUTHORIZED_PANEL_IDS:
        return True
    row = db.execute("SELECT 1 FROM panel_owners WHERE guild_id=? AND user_id=?", (member.guild.id, member.id)).fetchone()
    return bool(row)

async def owner_only(interaction):
    if not is_owner(interaction):
        await interaction.response.send_message(
            "Você não tem autorização para usar esta função.", ephemeral=True
        )
        return False
    return True

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True

class ApplicationModal(discord.ui.Modal):
    def __init__(self, kind):
        super().__init__(title=f"Candidatura: {kind.upper()}")
        self.kind = kind
        self.nick = discord.ui.TextInput(label="Nick no jogo", max_length=80)
        self.presentation = discord.ui.TextInput(
            label="Experiência / apresentação",
            style=discord.TextStyle.paragraph, max_length=700
        )
        self.add_item(self.nick)
        self.add_item(self.presentation)

    async def on_submit(self, interaction: discord.Interaction):
        answers = json.dumps(
            {"nick": str(self.nick), "presentation": str(self.presentation)},
            ensure_ascii=False
        )
        db.execute(
            "INSERT INTO applications(guild_id,applicant_id,kind,answers) VALUES(?,?,?,?)",
            (interaction.guild.id, interaction.user.id, self.kind, answers)
        )
        db.commit()
        purpose = "candidaturas_adm" if self.kind == "adm" else "candidaturas_analista"
        row = db.execute(
            "SELECT channel_id FROM channel_links WHERE guild_id=? AND purpose=?",
            (interaction.guild.id, purpose)
        ).fetchone()
        if not row:
            return await interaction.response.send_message(
                "Candidatura registrada, mas o canal de análise ainda não foi configurado.",
                ephemeral=True
            )
        channel = interaction.guild.get_channel(row["channel_id"])
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message(
                "Candidatura registrada, mas o canal configurado não está disponível.",
                ephemeral=True
            )
        embed = discord.Embed(title=f"Nova candidatura — {self.kind.upper()}",
                              color=discord.Color.dark_red())
        embed.add_field(name="Candidato", value=f"{interaction.user.mention} (`{interaction.user.id}`)", inline=False)
        embed.add_field(name="Nick", value=str(self.nick), inline=True)
        embed.add_field(name="Apresentação", value=str(self.presentation), inline=False)
        await channel.send(embed=embed)
        await interaction.response.send_message("Candidatura enviada para análise.", ephemeral=True)

class RecruitmentView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Candidatar-se a ADM", style=discord.ButtonStyle.primary,
                       custom_id="invictus:apply:adm")
    async def apply_adm(self, interaction, button):
        await interaction.response.send_modal(ApplicationModal("adm"))

    @discord.ui.button(label="Candidatar-se a Analista", style=discord.ButtonStyle.secondary,
                       custom_id="invictus:apply:analyst")
    async def apply_analyst(self, interaction, button):
        await interaction.response.send_modal(ApplicationModal("analista"))

class InvictusBot(commands.Bot):
    async def setup_hook(self):
        self.add_view(RecruitmentView())
        self.add_view(InviteHubView())
        self.add_view(SingleRecruitmentView("adm"))
        self.add_view(SingleRecruitmentView("analista"))
        pending_rows = db.execute("SELECT id,message_id FROM exposed_pending WHERE status='pending' AND message_id IS NOT NULL").fetchall()
        for row in pending_rows:
            self.add_view(ExposedReviewView(int(row["id"])), message_id=int(row["message_id"]))
        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            log.info("Comandos sincronizados no servidor %s", GUILD_ID)
        else:
            await self.tree.sync()
            log.info("Comandos globais sincronizados.")

bot = InvictusBot(command_prefix=".", intents=intents)
invite_cache = {}

@bot.event
async def on_ready():
    log.info("Conectado como %s (%s)", bot.user, bot.user.id)
    for guild in bot.guilds:
        defaults = {
            "exposed": 1581744220396458132,
            "black_list": 1581744220396458133,
            "documentos_analista": 1581744219192692879,
            "documentos_adm": 1581744218991501387,
        }
        for purpose, channel_id in defaults.items():
            db.execute(
                "INSERT OR IGNORE INTO channel_links(guild_id,purpose,channel_id) VALUES(?,?,?)",
                (guild.id, purpose, channel_id)
            )
        db.commit()
        try:
            invites = await guild.invites()
            invite_cache[guild.id] = {i.code: (i.uses or 0, i.inviter.id if i.inviter else None) for i in invites}
            for invite in invites:
                db.execute(
                    "INSERT INTO invite_codes(guild_id,code,inviter_id,uses) VALUES(?,?,?,?) "
                    "ON CONFLICT(guild_id,code) DO UPDATE SET inviter_id=excluded.inviter_id,uses=excluded.uses",
                    (guild.id, invite.code, invite.inviter.id if invite.inviter else None, invite.uses or 0)
                )
            db.commit()
        except discord.Forbidden:
            log.warning("Sem permissão Gerenciar Servidor para rastrear convites em %s", guild.id)
        except discord.HTTPException as exc:
            log.warning("Não foi possível carregar convites de %s: %s", guild.id, exc)

@bot.event
async def on_invite_create(invite: discord.Invite):
    if not invite.guild:
        return
    invite_cache.setdefault(invite.guild.id, {})[invite.code] = (invite.uses or 0, invite.inviter.id if invite.inviter else None)
    db.execute(
        "INSERT INTO invite_codes(guild_id,code,inviter_id,uses) VALUES(?,?,?,?) "
        "ON CONFLICT(guild_id,code) DO UPDATE SET inviter_id=excluded.inviter_id,uses=excluded.uses",
        (invite.guild.id, invite.code, invite.inviter.id if invite.inviter else None, invite.uses or 0)
    )
    db.commit()

@bot.event
async def on_invite_delete(invite: discord.Invite):
    if invite.guild:
        invite_cache.setdefault(invite.guild.id, {}).pop(invite.code, None)

@bot.event
async def on_member_join(member: discord.Member):
    inviter_id = None
    used_code = None
    try:
        current = await member.guild.invites()
        before = invite_cache.get(member.guild.id, {})
        for invite in current:
            uses = invite.uses or 0
            old_uses = before.get(invite.code, (uses, None))[0]
            if uses > old_uses:
                used_code = invite.code
                inviter_id = invite.inviter.id if invite.inviter else before.get(invite.code, (0, None))[1]
                break
        invite_cache[member.guild.id] = {i.code: (i.uses or 0, i.inviter.id if i.inviter else None) for i in current}
        for invite in current:
            db.execute(
                "INSERT INTO invite_codes(guild_id,code,inviter_id,uses) VALUES(?,?,?,?) "
                "ON CONFLICT(guild_id,code) DO UPDATE SET inviter_id=excluded.inviter_id,uses=excluded.uses",
                (member.guild.id, invite.code, invite.inviter.id if invite.inviter else None, invite.uses or 0)
            )
    except (discord.Forbidden, discord.HTTPException) as exc:
        log.warning("Não foi possível identificar convite usado: %s", exc)
    db.execute(
        "INSERT INTO invite_joins(guild_id,member_id,inviter_id,invite_code) VALUES(?,?,?,?)",
        (member.guild.id, member.id, inviter_id, used_code)
    )
    db.commit()
    if inviter_id:
        audit(member.guild.id, inviter_id, "invite_attributed", f"{member} entrou usando {used_code}")


INVITE_PURPOSES = {
    "rules": ("invite_rules", "📜 REGRAS DE INVITES"),
    "hub": ("invite_hub", "📨 CENTRAL DE INVITES"),
    "events": ("invite_events", "🎁 EVENTOS DE INVITES"),
}

class InviteHubView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Convidar um amigo", emoji="👥", style=discord.ButtonStyle.success, custom_id="invictus:invites:create")
    async def create_invite(self, interaction, button):
        try:
            invite = await interaction.channel.create_invite(max_age=0, max_uses=0, unique=True, reason=f"Convite solicitado por {interaction.user}")
            await interaction.response.send_message(f"Aqui está seu link de convite: {invite.url}", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("Não tenho permissão para criar convites neste canal. Peça à administração para liberar Criar convite.", ephemeral=True)

    @discord.ui.button(label="Meus convites", emoji="📊", style=discord.ButtonStyle.primary, custom_id="invictus:invites:mine")
    async def my_invites(self, interaction, button):
        row = db.execute("SELECT COUNT(*) AS n FROM invite_joins WHERE guild_id=? AND inviter_id=?", (interaction.guild.id, interaction.user.id)).fetchone()
        await interaction.response.send_message(f"Você tem **{row['n']}** entrada(s) atribuída(s) aos seus convites registrados.", ephemeral=True)

    @discord.ui.button(label="Ranking", emoji="🏆", style=discord.ButtonStyle.secondary, custom_id="invictus:invites:ranking")
    async def ranking(self, interaction, button):
        rows = db.execute("SELECT inviter_id,COUNT(*) AS total FROM invite_joins WHERE guild_id=? AND inviter_id IS NOT NULL GROUP BY inviter_id ORDER BY total DESC LIMIT 10", (interaction.guild.id,)).fetchall()
        text = "\n".join(f"**{i}.** <@{r['inviter_id']}> — **{r['total']}**" for i,r in enumerate(rows,1)) or "Ainda não há convites atribuídos."
        await interaction.response.send_message("🏆 **RANKING DE INVITES**\\n"+text, ephemeral=True)

class InvitePublishModal(discord.ui.Modal, title="Publicar / editar canal de Invites"):
    title_input = discord.ui.TextInput(label="Título", max_length=256)
    body_input = discord.ui.TextInput(label="Descrição", style=discord.TextStyle.paragraph, max_length=3500)
    channel_input = discord.ui.TextInput(label="ID do canal", max_length=25)
    color_input = discord.ui.TextInput(label="Cor hexadecimal (ex.: #B5121B)", default="#B5121B", max_length=7, required=False)
    footer_input = discord.ui.TextInput(label="Rodapé", default="INVICTUS ESPORTS", max_length=200, required=False)

    def __init__(self, purpose):
        super().__init__()
        self.purpose = purpose

    async def on_submit(self, interaction):
        if not await owner_only(interaction): return
        try:
            cid = int(self.channel_input.value)
            color = discord.Color.from_str(self.color_input.value.strip() or "#B5121B")
        except (ValueError, TypeError):
            return await interaction.response.send_message("ID de canal ou cor inválida. Use hexadecimal, como #B5121B.", ephemeral=True)
        channel = interaction.guild.get_channel(cid)
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message("Canal de texto não encontrado.", ephemeral=True)
        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            return await interaction.response.send_message("Preciso de Ver canal, Enviar mensagens e Inserir links nesse canal.", ephemeral=True)
        title, body, footer = self.title_input.value.strip(), self.body_input.value.strip(), self.footer_input.value.strip()
        embed = discord.Embed(title=title, description=body, color=color)
        if footer: embed.set_footer(text=footer)
        old = db.execute("SELECT message_id,channel_id FROM managed_publications WHERE guild_id=? AND purpose=?", (interaction.guild.id,self.purpose)).fetchone()
        view = InviteHubView() if self.purpose == "invite_hub" else None
        message = None
        if old and int(old["channel_id"]) == channel.id:
            try:
                message = await channel.fetch_message(int(old["message_id"]))
                await message.edit(embed=embed, view=view)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                message = None
        if message is None:
            message = await channel.send(embed=embed, view=view, allowed_mentions=discord.AllowedMentions.none())
        db.execute("INSERT INTO managed_publications(guild_id,purpose,channel_id,message_id,title,body,color,footer) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(guild_id,purpose) DO UPDATE SET channel_id=excluded.channel_id,message_id=excluded.message_id,title=excluded.title,body=excluded.body,color=excluded.color,footer=excluded.footer", (interaction.guild.id,self.purpose,channel.id,message.id,title,body,self.color_input.value.strip() or "#B5121B",footer))
        db.commit(); audit(interaction.guild.id,interaction.user.id,"invite_publication",f"{self.purpose} em {channel.id}")
        await interaction.response.send_message(f"Publicação de **{title}** salva em {channel.mention}.",ephemeral=True)

class InviteAdminView(discord.ui.View):
    def __init__(self): super().__init__(timeout=180)
    async def interaction_check(self, interaction): return await owner_only(interaction)
    @discord.ui.button(label="Regras Invites", emoji="📜", style=discord.ButtonStyle.secondary)
    async def rules(self, interaction, button): await interaction.response.send_modal(InvitePublishModal("invite_rules"))
    @discord.ui.button(label="Central Invites", emoji="📨", style=discord.ButtonStyle.primary)
    async def hub(self, interaction, button): await interaction.response.send_modal(InvitePublishModal("invite_hub"))
    @discord.ui.button(label="Eventos Invites", emoji="🎁", style=discord.ButtonStyle.success)
    async def events(self, interaction, button): await interaction.response.send_modal(InvitePublishModal("invite_events"))

class RecruitmentPublishModal(discord.ui.Modal, title="Publicar candidatura"):
    title_input = discord.ui.TextInput(label="Título", max_length=256)
    body_input = discord.ui.TextInput(label="Descrição", style=discord.TextStyle.paragraph, max_length=3000)
    channel_input = discord.ui.TextInput(label="ID do canal de publicação", max_length=25)
    color_input = discord.ui.TextInput(label="Cor hexadecimal", default="#B5121B", max_length=7)
    footer_input = discord.ui.TextInput(label="Rodapé", default="INVICTUS ESPORTS", max_length=200, required=False)
    def __init__(self, kind): super().__init__(); self.kind=kind
    async def on_submit(self, interaction):
        if not await owner_only(interaction): return
        try: cid=int(self.channel_input.value); color=discord.Color.from_str(self.color_input.value)
        except ValueError: return await interaction.response.send_message("ID ou cor inválida.",ephemeral=True)
        channel=interaction.guild.get_channel(cid)
        if not isinstance(channel,discord.TextChannel): return await interaction.response.send_message("Canal não encontrado.",ephemeral=True)
        if not channel.permissions_for(interaction.guild.me).send_messages or not channel.permissions_for(interaction.guild.me).embed_links:
            return await interaction.response.send_message("O bot precisa enviar mensagens e inserir links nesse canal.",ephemeral=True)
        label="CANDIDATE-SE PARA ADM" if self.kind=="adm" else "CANDIDATE-SE PARA ANALISTA"
        embed=discord.Embed(title=self.title_input.value,description=self.body_input.value,color=color)
        if self.footer_input.value: embed.set_footer(text=self.footer_input.value)
        view=SingleRecruitmentView(self.kind)
        await channel.send(embed=embed,view=view,allowed_mentions=discord.AllowedMentions.none())
        audit(interaction.guild.id,interaction.user.id,"recruitment_published",f"{self.kind} em {channel.id}")
        await interaction.response.send_message(f"Publicação **{label}** enviada em {channel.mention}.",ephemeral=True)

class SingleRecruitmentView(discord.ui.View):
    def __init__(self,kind):
        super().__init__(timeout=None)
        self.kind=kind
        button=discord.ui.Button(label="CANDIDATE-SE PARA ADM" if kind=="adm" else "CANDIDATE-SE PARA ANALISTA",
                                 style=discord.ButtonStyle.success,
                                 custom_id=f"invictus:apply:{kind}:published")
        button.callback=self.apply
        self.add_item(button)
    async def apply(self,interaction):
        await interaction.response.send_modal(ApplicationModal(self.kind))

class RecruitmentAdminView(discord.ui.View):
    def __init__(self): super().__init__(timeout=180)
    async def interaction_check(self,interaction): return await owner_only(interaction)
    @discord.ui.button(label="Publicar seja ADM",emoji="🛡️",style=discord.ButtonStyle.primary)
    async def adm(self,interaction,button): await interaction.response.send_modal(RecruitmentPublishModal("adm"))
    @discord.ui.button(label="Publicar seja Analista",emoji="🔍",style=discord.ButtonStyle.secondary)
    async def analyst(self,interaction,button): await interaction.response.send_modal(RecruitmentPublishModal("analista"))

class AdminPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)

    async def interaction_check(self, interaction):
        return await owner_only(interaction)

    @discord.ui.button(label="Gerenciar cargos", emoji="👥", style=discord.ButtonStyle.primary)
    async def roles(self, interaction, button):
        await interaction.response.send_message(
            "Use `/sincronizar_cargos` para listar os cargos e `/cadastrar_cargo` para vincular uma função.",
            ephemeral=True
        )

    @discord.ui.button(label="Cadastrar canais", emoji="🔧", style=discord.ButtonStyle.secondary)
    async def channels(self, interaction, button):
        await interaction.response.send_message(
            "Use `/cadastrar_canal` para associar um canal existente a uma finalidade.", ephemeral=True
        )

    @discord.ui.button(label="Sistema de INVITES", emoji="🔗", style=discord.ButtonStyle.primary)
    async def invite_system(self, interaction, button):
        await interaction.response.send_message(
            "🔗 **SISTEMA DE INVITES**\nEscolha qual canal deseja publicar ou editar.",
            view=InviteAdminView(), ephemeral=True
        )

    @discord.ui.button(label="Publicar candidatura", emoji="📋", style=discord.ButtonStyle.success)
    async def recruitment(self, interaction, button):
        await interaction.response.send_message(
            "Escolha o tipo de candidatura para configurar a publicação.",
            view=RecruitmentAdminView(), ephemeral=True
        )

    @discord.ui.button(label="Gerenciar EXPOSED", emoji="🚨", style=discord.ButtonStyle.secondary)
    async def exposed(self, interaction, button):
        await interaction.response.send_message(
            "Use `/exposed_cargo` para controlar quem pode publicar diretamente e `/exposed` para registrar um caso.",
            ephemeral=True
        )

    @discord.ui.button(label="Gerenciar donos adicionais", emoji="👑", style=discord.ButtonStyle.secondary)
    async def owners(self, interaction, button):
        await interaction.response.send_message(
            "Somente os dois donos principais podem adicionar ou remover donos adicionais.",
            view=PanelOwnersView(), ephemeral=True
        )

    @discord.ui.button(label="Ver registros", emoji="🧾", style=discord.ButtonStyle.secondary)
    async def logs(self, interaction, button):
        rows = db.execute(
            "SELECT actor_id,action,details,created_at FROM audit_log WHERE guild_id=? ORDER BY id DESC LIMIT 8",
            (interaction.guild.id,)
        ).fetchall()
        if not rows:
            return await interaction.response.send_message("Ainda não há registros.", ephemeral=True)
        content = "\n".join(
            f"<@{r['actor_id']}> — **{r['action']}**: {r['details']} ({r['created_at']})"
            for r in rows
        )
        await interaction.response.send_message(content[:1900], ephemeral=True)

@bot.tree.command(name="paineldono", description="Abre o painel administrativo da INVICTUS.")
@app_commands.guild_only()
async def paineldono(interaction: discord.Interaction):
    if not await owner_only(interaction):
        return
    embed = discord.Embed(
        title="👑 INVICTUS MANAGER",
        description="Central administrativa. Escolha uma área abaixo.",
        color=discord.Color.dark_red()
    )
    embed.add_field(name="Cargos", value="Sincronização e cadastro", inline=True)
    embed.add_field(name="Canais", value="Cadastro por finalidade", inline=True)
    embed.add_field(name="EXPOSED", value="Registros e revisão", inline=True)
    embed.add_field(name="Anúncios", value="Regras, avisos e comunicados via `/anunciar`", inline=True)
    embed.add_field(name="🔗 Sistema de Invites", value="Publicar e editar regras, central e eventos", inline=True)
    embed.add_field(name="📋 Recrutamento", value="Publicar seja ADM e seja Analista", inline=True)
    await interaction.response.send_message(embed=embed, view=AdminPanelView(), ephemeral=True)

@bot.tree.command(name="sincronizar_cargos", description="Lista os cargos existentes, com os principais primeiro.")
@app_commands.guild_only()
async def sincronizar_cargos(interaction: discord.Interaction):
    if not await owner_only(interaction):
        return
    roles = [r for r in interaction.guild.roles if not r.is_default() and not r.managed]
    roles.sort(key=lambda r: (0 if r.name.upper() in IMPORTANT_ROLES else 1,
                              IMPORTANT_ROLES.index(r.name.upper()) if r.name.upper() in IMPORTANT_ROLES else -r.position))
    lines = []
    for role in roles[:45]:
        label = "⭐ Principal" if role.name.upper() in IMPORTANT_ROLES else "Outro cargo"
        lines.append(f"**{role.name}** — `{role.id}` — {label}")
    await interaction.response.send_message(
        "Cargos encontrados (principais primeiro):\n" + ("\n".join(lines) or "Nenhum cargo encontrado."),
        ephemeral=True
    )

@bot.tree.command(name="cadastrar_cargo", description="Vincula um cargo existente a uma função do bot.")
@app_commands.guild_only()
@app_commands.describe(cargo_id="ID do cargo", funcao="Função do cargo", nivel="Permissão no bot")
@app_commands.choices(nivel=[
    app_commands.Choice(name="Sem acesso administrativo", value="none"),
    app_commands.Choice(name="Revisar candidaturas ADM", value="review_adm"),
    app_commands.Choice(name="Revisar candidaturas Analista", value="review_analyst"),
    app_commands.Choice(name="Gerenciar equipe", value="team_manage")
])
async def cadastrar_cargo(interaction: discord.Interaction, cargo_id: str, funcao: str,
                          nivel: app_commands.Choice[str]):
    if not await owner_only(interaction):
        return
    try:
        role_id = int(cargo_id)
    except ValueError:
        return await interaction.response.send_message("ID inválido.", ephemeral=True)
    role = interaction.guild.get_role(role_id)
    if not role or role.is_default() or role.managed:
        return await interaction.response.send_message("Cargo não encontrado ou incompatível.", ephemeral=True)
    db.execute(
        "INSERT INTO role_links(guild_id,role_id,function,access_level) VALUES(?,?,?,?) "
        "ON CONFLICT(guild_id,role_id) DO UPDATE SET function=excluded.function,access_level=excluded.access_level",
        (interaction.guild.id, role.id, funcao[:80], nivel.value)
    )
    db.commit()
    audit(interaction.guild.id, interaction.user.id, "role_linked", f"{role.name}: {funcao} / {nivel.value}")
    await interaction.response.send_message(f"Cargo **{role.name}** vinculado à função **{funcao}**.", ephemeral=True)

@bot.tree.command(name="cadastrar_canal", description="Vincula um canal existente a uma finalidade.")
@app_commands.guild_only()
@app_commands.describe(finalidade="Finalidade do canal", canal_id="ID do canal")
async def cadastrar_canal(interaction: discord.Interaction, finalidade: str, canal_id: str):
    if not await owner_only(interaction):
        return
    if finalidade not in CHANNEL_PURPOSES:
        return await interaction.response.send_message(
            "Finalidade inválida. Opções: " + ", ".join(CHANNEL_PURPOSES), ephemeral=True
        )
    try:
        channel_id = int(canal_id)
    except ValueError:
        return await interaction.response.send_message("ID inválido.", ephemeral=True)
    channel = interaction.guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return await interaction.response.send_message("Canal de texto não encontrado neste servidor.", ephemeral=True)
    perms = channel.permissions_for(interaction.guild.me)
    if not perms.view_channel or not perms.send_messages:
        return await interaction.response.send_message(
            "O bot precisa de Ver canal e Enviar mensagens nesse canal.", ephemeral=True
        )
    db.execute(
        "INSERT INTO channel_links(guild_id,purpose,channel_id) VALUES(?,?,?) "
        "ON CONFLICT(guild_id,purpose) DO UPDATE SET channel_id=excluded.channel_id",
        (interaction.guild.id, finalidade, channel.id)
    )
    db.commit()
    audit(interaction.guild.id, interaction.user.id, "channel_linked", f"{finalidade}: {channel.id}")
    await interaction.response.send_message(f"Canal {channel.mention} cadastrado para **{finalidade}**.", ephemeral=True)

@bot.tree.command(name="painel_recrutamento", description="Publica botões de candidatura no canal atual.")
@app_commands.guild_only()
async def painel_recrutamento(interaction: discord.Interaction):
    if not await owner_only(interaction):
        return
    embed = discord.Embed(
        title="INVICTUS ESPORTS — RECRUTAMENTO",
        description="Escolha a área para enviar sua candidatura.",
        color=discord.Color.dark_red()
    )
    await interaction.channel.send(embed=embed, view=RecruitmentView())
    await interaction.response.send_message("Painel de recrutamento publicado.", ephemeral=True)

@bot.tree.command(name="anunciar", description="Publica avisos personalizados com opção de @everyone.")
@app_commands.guild_only()
@app_commands.describe(canal_id="ID do canal", titulo="Título", mensagem="Texto", everyone="True para mencionar @everyone; False para não mencionar")
async def anunciar(interaction: discord.Interaction, canal_id: str, titulo: str, mensagem: str, everyone: bool = False):
    if not await owner_only(interaction):
        return
    try:
        cid = int(canal_id)
    except ValueError:
        return await interaction.response.send_message("ID inválido.", ephemeral=True)
    channel = interaction.guild.get_channel(cid)
    if not isinstance(channel, discord.TextChannel):
        return await interaction.response.send_message("Canal de texto não encontrado.", ephemeral=True)
    perms = channel.permissions_for(interaction.guild.me)
    if not perms.view_channel or not perms.send_messages or not perms.embed_links:
        return await interaction.response.send_message("O bot precisa de Ver canal, Enviar mensagens e Inserir links nesse canal.", ephemeral=True)
    if everyone and not channel.permissions_for(interaction.guild.me).mention_everyone:
        return await interaction.response.send_message("O bot não tem permissão para mencionar @everyone nesse canal.", ephemeral=True)
    embed = discord.Embed(title=titulo[:256], description=mensagem[:4000], color=discord.Color.dark_red())
    embed.set_footer(text="INVICTUS ESPORTS")
    allowed = discord.AllowedMentions(everyone=True, users=False, roles=False, replied_user=False) if everyone else discord.AllowedMentions.none()
    await channel.send(content="@everyone" if everyone else None, embed=embed, allowed_mentions=allowed)
    audit(interaction.guild.id, interaction.user.id, "announcement", f"Publicado em {channel.id}; everyone={everyone}")
    await interaction.response.send_message(f"Anúncio publicado em {channel.mention}. @everyone: **{str(everyone).upper()}**.", ephemeral=True)

@bot.tree.command(name="publicar_candidatura", description="Abre o publicador separado de ADM e Analista.")
@app_commands.guild_only()
async def publicar_candidatura(interaction: discord.Interaction):
    if not await owner_only(interaction): return
    await interaction.response.send_message("Escolha qual publicação deseja criar:",view=RecruitmentAdminView(),ephemeral=True)

@bot.tree.command(name="painelinvites", description="Mostra o ranking e os registros de convites do servidor.")
@app_commands.guild_only()
async def painelinvites(interaction: discord.Interaction):
    if not await owner_only(interaction):
        return
    rows = db.execute(
        "SELECT inviter_id,COUNT(*) AS total FROM invite_joins WHERE guild_id=? AND inviter_id IS NOT NULL GROUP BY inviter_id ORDER BY total DESC LIMIT 15",
        (interaction.guild.id,)
    ).fetchall()
    total = db.execute("SELECT COUNT(*) AS n FROM invite_joins WHERE guild_id=? AND inviter_id IS NOT NULL", (interaction.guild.id,)).fetchone()["n"]
    embed = discord.Embed(title="📨 INVICTUS • PAINEL DE INVITES", description=f"Entradas atribuídas a convites: **{total}**", color=discord.Color.dark_red())
    if rows:
        embed.add_field(name="🏆 Ranking de convites", value="\n".join(f"**{i}.** <@{r['inviter_id']}> — **{r['total']}** entrada(s)" for i, r in enumerate(rows, 1)), inline=False)
    else:
        embed.add_field(name="Ranking", value="Ainda não há entradas atribuídas. O bot precisa da permissão **Gerenciar servidor** para consultar os convites.", inline=False)
    embed.set_footer(text="A atribuição pode falhar em convites temporários, vanity URL ou quando o Discord não disponibiliza os usos.")
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="convites", description="Consulta quantas entradas foram atribuídas a você.")
@app_commands.guild_only()
async def convites(interaction: discord.Interaction):
    row = db.execute("SELECT COUNT(*) AS n FROM invite_joins WHERE guild_id=? AND inviter_id=?", (interaction.guild.id, interaction.user.id)).fetchone()
    await interaction.response.send_message(f"📨 Você tem **{row['n']}** entrada(s) atribuída(s) aos seus convites registrados.", ephemeral=True)


def member_has_configured_role(member: discord.Member, table: str) -> bool:
    if member.id in AUTHORIZED_PANEL_IDS:
        return True
    rows = db.execute(f"SELECT role_id FROM {table} WHERE guild_id=?", (member.guild.id,)).fetchall()
    allowed = {int(row["role_id"]) for row in rows}
    return any(role.id in allowed for role in member.roles)


def configured_channel(guild: discord.Guild, purpose: str):
    row = db.execute(
        "SELECT channel_id FROM channel_links WHERE guild_id=? AND purpose=?",
        (guild.id, purpose)
    ).fetchone()
    return guild.get_channel(int(row["channel_id"])) if row else None


class ExposedPublishedView(discord.ui.View):
    """Mantido sem ações de Black List; a gestão de Black List não faz parte do .expo."""
    def __init__(self, case_id: int):
        super().__init__(timeout=None)
        self.case_id = case_id


async def publish_exposed_case(guild, actor_id, player_name, ff_id, reason, evidence_url, status="confirmado"):
    channel = configured_channel(guild, "exposed")
    if not isinstance(channel, discord.TextChannel):
        raise RuntimeError("O canal #exposed ainda não está disponível. Confira o ID cadastrado.")
    embed = discord.Embed(
        title="🚨 REGISTRO EXPOSED",
        description="Registro publicado pela equipe INVICTUS. As informações devem ser tratadas com responsabilidade.",
        color=discord.Color.dark_red()
    )
    embed.add_field(name="Jogador", value=player_name[:150], inline=True)
    embed.add_field(name="ID do Free Fire", value=ff_id[:80], inline=True)
    embed.add_field(name="Status", value=status.upper(), inline=True)
    embed.add_field(name="Motivo / análise", value=reason[:1000], inline=False)
    embed.add_field(name="Responsável pelo registro", value=f"<@{actor_id}>", inline=False)
    if evidence_url:
        embed.add_field(name="Evidência", value=evidence_url[:1000], inline=False)
    embed.set_footer(text="INVICTUS ESPORTS • Registros sujeitos a correção/contestação")
    cur = db.execute(
        "INSERT INTO exposed_cases(guild_id,actor_id,player_name,ff_id,reason,evidence_url,status,message_id) VALUES(?,?,?,?,?,?,?,NULL)",
        (guild.id, actor_id, player_name[:150], ff_id[:80], reason[:1000], evidence_url[:1000], status)
    )
    db.commit()
    case_id = cur.lastrowid
    message = await channel.send(embed=embed, view=ExposedPublishedView(case_id), allowed_mentions=discord.AllowedMentions.none())
    db.execute("UPDATE exposed_cases SET message_id=? WHERE id=?", (message.id, case_id))
    db.commit()
    audit(guild.id, actor_id, "exposed_published", f"{player_name} / FF {ff_id} / {status}")
    return message


class ExposedReviewView(discord.ui.View):
    def __init__(self, pending_id: int):
        super().__init__(timeout=None)
        self.pending_id = pending_id
        approve = discord.ui.Button(label="Aprovar e publicar", style=discord.ButtonStyle.danger, custom_id=f"invictus:exposed:approve:{pending_id}")
        approve.callback = self.approve
        reject = discord.ui.Button(label="Recusar", style=discord.ButtonStyle.secondary, custom_id=f"invictus:exposed:deny:{pending_id}")
        reject.callback = self.deny
        self.add_item(approve)
        self.add_item(reject)

    async def interaction_check(self, interaction: discord.Interaction):
        if not member_has_configured_role(interaction.user, "exposed_roles"):
            await interaction.response.send_message("Você não tem permissão para revisar EXPOSED.", ephemeral=True)
            return False
        return True

    async def approve(self, interaction: discord.Interaction):
        row = db.execute("SELECT * FROM exposed_pending WHERE id=? AND guild_id=? AND status='pending'", (self.pending_id, interaction.guild.id)).fetchone()
        if not row:
            return await interaction.response.send_message("Este pedido já foi resolvido ou não existe.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            msg = await publish_exposed_case(interaction.guild, row["actor_id"], row["player_name"], row["ff_id"], row["reason"], row["evidence_url"], "confirmado pela equipe")
            db.execute("UPDATE exposed_pending SET status='approved' WHERE id=?", (self.pending_id,))
            db.commit()
            await interaction.message.edit(content=f"Caso aprovado por {interaction.user.mention} e publicado: {msg.jump_url}", view=None)
            await interaction.followup.send("Caso publicado.", ephemeral=True)
        except Exception as exc:
            await interaction.followup.send(f"Não foi possível publicar: {exc}", ephemeral=True)

    async def deny(self, interaction: discord.Interaction):
        db.execute("UPDATE exposed_pending SET status='rejected' WHERE id=? AND guild_id=? AND status='pending'", (self.pending_id, interaction.guild.id))
        db.commit()
        await interaction.response.edit_message(content=f"Caso recusado por {interaction.user.mention}.", view=None)
        audit(interaction.guild.id, interaction.user.id, "exposed_rejected", f"Pedido #{self.pending_id}")


# ===================== PAINEL UNICO .expo =====================
def _audit_simple(guild_id, actor_id, action, details):
    audit(guild_id, actor_id, action, details)

class ExposedRegisterModal(discord.ui.Modal, title="Registrar EXPOSED"):
    jogador = discord.ui.TextInput(label="Nick do jogador no Free Fire", max_length=80)
    ffid = discord.ui.TextInput(label="ID do Free Fire", max_length=40)
    motivo = discord.ui.TextInput(label="Motivo / análise", style=discord.TextStyle.paragraph, max_length=900)
    discord_id = discord.ui.TextInput(label="ID do Discord do jogador (opcional)", required=False, max_length=25)
    def __init__(self, ctx_user_id):
        super().__init__()
        self.ctx_user_id = ctx_user_id
    async def on_submit(self, interaction: discord.Interaction):
        if not (is_owner_for_member(interaction.user) or is_exposed_staff(interaction.user)):
            return await interaction.response.send_message("Você não tem autorização para registrar EXPOSED.", ephemeral=True)
        channel = configured_channel(interaction.guild, "exposed")
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message("Canal #exposed não configurado ou inacessível.", ephemeral=True)
        did = str(self.discord_id.value).strip()
        target = f"<@{did}>" if did.isdigit() else (did[:80] if did else "Não informado")
        embed = discord.Embed(title="🚨 REGISTRO EXPOSED", description="Registro da equipe INVICTUS ESPORTS. Informações sujeitas a revisão e contestação.", color=discord.Color.dark_red())
        embed.add_field(name="Jogador", value=self.jogador.value[:80], inline=True)
        embed.add_field(name="ID do Free Fire", value=self.ffid.value[:40], inline=True)
        embed.add_field(name="Discord do jogador", value=target, inline=False)
        embed.add_field(name="Motivo / análise", value=self.motivo.value[:900], inline=False)
        embed.add_field(name="Responsável pelo registro", value=interaction.user.mention, inline=False)
        embed.set_footer(text="INVICTUS ESPORTS • Evidências podem ser anexadas diretamente abaixo desta publicação.")
        msg = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        cur = db.execute("INSERT INTO exposed_cases(guild_id,actor_id,player_name,ff_id,reason,evidence_url,status,message_id) VALUES(?,?,?,?,?,?,?,?)", (interaction.guild.id, interaction.user.id, self.jogador.value[:150], self.ffid.value[:80], self.motivo.value[:1000], "", "registrado", msg.id))
        db.commit()
        _audit_simple(interaction.guild.id, interaction.user.id, "exposed_created", f"#{cur.lastrowid} {self.jogador.value} / {self.ffid.value}")
        await interaction.response.send_message(f"Registro #{cur.lastrowid} publicado em {msg.jump_url}. Agora você pode enviar a imagem diretamente no canal.", ephemeral=True)

class ExposedEditModal(discord.ui.Modal, title="Editar registro EXPOSED"):
    registro = discord.ui.TextInput(label="Número do registro", max_length=10)
    motivo = discord.ui.TextInput(label="Novo motivo / análise", style=discord.TextStyle.paragraph, max_length=900)
    async def on_submit(self, interaction: discord.Interaction):
        if not (is_owner_for_member(interaction.user) or is_exposed_staff(interaction.user)):
            return await interaction.response.send_message("Sem autorização.", ephemeral=True)
        if not str(self.registro.value).isdigit():
            return await interaction.response.send_message("Número de registro inválido.", ephemeral=True)
        row = db.execute("SELECT * FROM exposed_cases WHERE guild_id=? AND id=?", (interaction.guild.id, int(self.registro.value))).fetchone()
        if not row:
            return await interaction.response.send_message("Registro não encontrado.", ephemeral=True)
        channel = configured_channel(interaction.guild, "exposed")
        if not isinstance(channel, discord.TextChannel) or not row['message_id']:
            return await interaction.response.send_message("Publicação não encontrada no canal.", ephemeral=True)
        try:
            msg = await channel.fetch_message(int(row['message_id']))
            embed = msg.embeds[0] if msg.embeds else discord.Embed(title="🚨 REGISTRO EXPOSED")
            # Atualiza o campo de motivo sem alterar os demais dados.
            found = False
            for i, field in enumerate(embed.fields):
                if field.name == "Motivo / análise":
                    embed.set_field_at(i, name=field.name, value=self.motivo.value[:900], inline=field.inline); found=True; break
            if not found: embed.add_field(name="Motivo / análise", value=self.motivo.value[:900], inline=False)
            await msg.edit(embed=embed)
            db.execute("UPDATE exposed_cases SET reason=? WHERE id=?", (self.motivo.value[:1000], int(self.registro.value)))
            db.commit()
            audit(interaction.guild.id, interaction.user.id, "exposed_edited", f"Registro #{self.registro.value}")
            await interaction.response.send_message("Registro atualizado.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("O bot não tem permissão para editar a publicação.", ephemeral=True)
        except discord.NotFound:
            await interaction.response.send_message("A mensagem publicada não foi encontrada.", ephemeral=True)

class ExposedPanelView(discord.ui.View):
    def __init__(self, admin=False):
        super().__init__(timeout=180)
        self.admin = admin
    async def interaction_check(self, interaction):
        if self.admin and not is_owner_for_member(interaction.user):
            await interaction.response.send_message("Somente donos podem usar esta opção.", ephemeral=True); return False
        if not self.admin and not (is_owner_for_member(interaction.user) or is_exposed_staff(interaction.user)):
            await interaction.response.send_message("Você não tem acesso ao EXPOSED.", ephemeral=True); return False
        return True
    @discord.ui.button(label="Registrar EXPOSED", emoji="🚨", style=discord.ButtonStyle.danger)
    async def register(self, interaction, button):
        await interaction.response.send_modal(ExposedRegisterModal(interaction.user.id))
    @discord.ui.button(label="Procurar jogador", emoji="🔎", style=discord.ButtonStyle.secondary)
    async def search(self, interaction, button):
        await interaction.response.send_message("Use a busca abaixo para informar nick, ID do Discord ou ID FF.", view=ExposedSearchView(), ephemeral=True)
    @discord.ui.button(label="Editar registro", emoji="✏️", style=discord.ButtonStyle.primary)
    async def edit(self, interaction, button):
        await interaction.response.send_modal(ExposedEditModal())

class ExposedSearchModal(discord.ui.Modal, title="Procurar EXPOSED"):
    busca = discord.ui.TextInput(label="Nick, ID Discord ou ID Free Fire", max_length=80)
    async def on_submit(self, interaction):
        if not (is_owner_for_member(interaction.user) or is_exposed_staff(interaction.user)):
            return await interaction.response.send_message("Sem autorização.", ephemeral=True)
        q = f"%{self.busca.value}%"
        rows = db.execute("SELECT id,player_name,ff_id,reason,created_at FROM exposed_cases WHERE guild_id=? AND (player_name LIKE ? OR ff_id LIKE ?) ORDER BY id DESC LIMIT 8", (interaction.guild.id,q,q)).fetchall()
        if not rows: return await interaction.response.send_message("Nenhum registro encontrado.", ephemeral=True)
        txt = "\n\n".join(f"**#{r['id']} — {r['player_name']}** | FF `{r['ff_id']}`\n{r['reason'][:180]}" for r in rows)
        await interaction.response.send_message(txt[:1900], ephemeral=True)
class ExposedSearchView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
    @discord.ui.button(label="Pesquisar", style=discord.ButtonStyle.primary)
    async def go(self, interaction, button):
        await interaction.response.send_modal(ExposedSearchModal())

class ExposedAdminToolsView(discord.ui.View):
    def __init__(self): super().__init__(timeout=180)
    @discord.ui.button(label="Adicionar cargo autorizado", style=discord.ButtonStyle.success)
    async def add_role(self, interaction, button): await interaction.response.send_modal(ExposedRoleModal(True))
    @discord.ui.button(label="Remover cargo autorizado", style=discord.ButtonStyle.danger)
    async def del_role(self, interaction, button): await interaction.response.send_modal(ExposedRoleModal(False))
    @discord.ui.button(label="Adicionar dono pelo ID", style=discord.ButtonStyle.success)
    async def add_owner(self, interaction, button): await interaction.response.send_modal(PanelOwnerModal(True))
    @discord.ui.button(label="Remover dono pelo ID", style=discord.ButtonStyle.danger)
    async def del_owner(self, interaction, button): await interaction.response.send_modal(PanelOwnerModal(False))
class ExposedRoleModal(discord.ui.Modal):
    cargo_id = discord.ui.TextInput(label="ID do cargo", max_length=25)
    def __init__(self, add): super().__init__(title="Adicionar cargo EXPOSED" if add else "Remover cargo EXPOSED"); self.add=add
    async def on_submit(self, interaction):
        if not is_primary_owner(interaction.user.id): return await interaction.response.send_message("Somente os donos principais podem alterar cargos.", ephemeral=True)
        if not self.cargo_id.value.isdigit(): return await interaction.response.send_message("ID inválido.", ephemeral=True)
        role=interaction.guild.get_role(int(self.cargo_id.value))
        if not role: return await interaction.response.send_message("Cargo não encontrado.", ephemeral=True)
        if self.add: db.execute("INSERT OR IGNORE INTO exposed_staff_roles(guild_id,role_id) VALUES(?,?)",(interaction.guild.id,role.id)); action="added"
        else: db.execute("DELETE FROM exposed_staff_roles WHERE guild_id=? AND role_id=?",(interaction.guild.id,role.id)); action="removed"
        db.commit(); audit(interaction.guild.id,interaction.user.id,"exposed_staff_role_"+action,role.name)
        await interaction.response.send_message(f"Cargo {role.mention} atualizado.",ephemeral=True)
class PanelOwnerModal(discord.ui.Modal):
    user_id = discord.ui.TextInput(label="ID do usuário Discord", max_length=25)
    def __init__(self, add): super().__init__(title="Adicionar dono" if add else "Remover dono adicional"); self.add=add
    async def on_submit(self, interaction):
        if not is_primary_owner(interaction.user.id): return await interaction.response.send_message("Somente donos principais podem gerenciar donos adicionais.",ephemeral=True)
        if not self.user_id.value.isdigit(): return await interaction.response.send_message("ID inválido.",ephemeral=True)
        uid=int(self.user_id.value)
        if uid in AUTHORIZED_PANEL_IDS: return await interaction.response.send_message("Esse é um dono principal protegido.",ephemeral=True)
        member=interaction.guild.get_member(uid)
        if self.add:
            if not member: return await interaction.response.send_message("A pessoa precisa estar no servidor para receber acesso.",ephemeral=True)
            db.execute("INSERT OR IGNORE INTO panel_owners(guild_id,user_id,added_by) VALUES(?,?,?)",(interaction.guild.id,uid,interaction.user.id)); action="added"
        else:
            db.execute("DELETE FROM panel_owners WHERE guild_id=? AND user_id=?",(interaction.guild.id,uid)); action="removed"
        db.commit(); audit(interaction.guild.id,interaction.user.id,"panel_owner_"+action,str(uid))
        await interaction.response.send_message("Acesso administrativo atualizado.",ephemeral=True)

class PanelOwnersView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)
    async def interaction_check(self, interaction):
        if not is_primary_owner(interaction.user.id):
            await interaction.response.send_message("Somente os donos principais podem gerenciar donos adicionais.", ephemeral=True)
            return False
        return True
    @discord.ui.button(label="Adicionar dono adicional", emoji="➕", style=discord.ButtonStyle.success)
    async def add_owner(self, interaction, button):
        await interaction.response.send_modal(PanelOwnerModal(True))
    @discord.ui.button(label="Remover dono adicional", emoji="➖", style=discord.ButtonStyle.danger)
    async def remove_owner(self, interaction, button):
        await interaction.response.send_modal(PanelOwnerModal(False))

@bot.command(name="expo")
async def expo_prefix(ctx):
    if not ctx.guild: return
    member=ctx.author
    admin=is_owner_for_member(member)
    staff=is_exposed_staff(member)
    if not admin and not staff:
        return await ctx.reply("Você não tem autorização para acessar o EXPOSED.", mention_author=False, delete_after=8)
    embed=discord.Embed(title="🚨 INVICTUS • EXPOSED", description="Central de registros e consulta.", color=discord.Color.dark_red())
    if admin:
        embed.add_field(name="Painel administrativo", value="Registrar, procurar, editar, remover, gerenciar cargos, gerenciar donos e consultar histórico.",inline=False)
        view=ExposedPanelView(admin=True)
        await ctx.reply(embed=embed,view=view,mention_author=False)
    else:
        embed.add_field(name="Acesso da equipe",value="Você pode registrar e editar EXPOSED. Ações administrativas ficam restritas aos donos.",inline=False)
        await ctx.reply(embed=embed,view=ExposedPanelView(admin=False),mention_author=False)

@bot.event
async def on_message(message):
    if message.author.bot: return
    await bot.process_commands(message)


if __name__ == "__main__":
    if not TOKEN or TOKEN == "COLOQUE_SEU_TOKEN_AQUI":
        raise RuntimeError("Configure DISCORD_TOKEN nas variáveis de ambiente.")
    bot.run(TOKEN)
