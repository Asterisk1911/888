import os
import json
import secrets
import threading
import requests
from kivy.app import App
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.spinner import Spinner
from kivy.uix.popup import Popup
from kivy.core.window import Window
from kivy.clock import Clock

Window.clearcolor = (0.08, 0.09, 0.12, 1)

# ─── Цвета ───────────────────────────────────────────────
C_BG      = (0.08, 0.09, 0.12, 1)
C_CARD    = (0.13, 0.14, 0.18, 1)
C_ACCENT  = (0.25, 0.55, 1.0,  1)
C_GREEN   = (0.2,  0.8,  0.4,  1)
C_RED     = (0.9,  0.3,  0.3,  1)
C_TEXT    = (0.95, 0.95, 0.95, 1)
C_MUTED   = (0.5,  0.5,  0.6,  1)

CONFIG_FILE = "mtproto_config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return {}

def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)

def styled_input(hint, password=False, text=""):
    ti = TextInput(
        hint_text=hint,
        text=text,
        password=password,
        multiline=False,
        size_hint_y=None,
        height=48,
        background_color=C_CARD,
        foreground_color=C_TEXT,
        hint_text_color=(*C_MUTED[:3], 1),
        cursor_color=C_ACCENT,
        font_size=15,
        padding=[12, 12],
    )
    return ti

def styled_btn(text, color=C_ACCENT, height=52):
    btn = Button(
        text=text,
        size_hint_y=None,
        height=height,
        background_color=color,
        color=C_TEXT,
        font_size=15,
        bold=True,
    )
    return btn

def make_separator():
    lbl = Label(size_hint_y=None, height=1,
                background_color=(0.2, 0.2, 0.3, 1))
    return lbl

# ─── SSH helper ──────────────────────────────────────────
def ssh_exec(host, port, user, password, commands, log_cb=None):
    """Выполняет список команд на сервере по SSH."""
    import paramiko
    output_lines = []
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(host, port=int(port), username=user,
                   password=password, timeout=30)
    for cmd in commands:
        if log_cb:
            Clock.schedule_once(lambda dt, c=cmd: log_cb(f"$ {c}"), 0)
        stdin, stdout, stderr = client.exec_command(cmd, timeout=120)
        out = stdout.read().decode(errors="replace").strip()
        err = stderr.read().decode(errors="replace").strip()
        if out:
            output_lines.append(out)
            if log_cb:
                Clock.schedule_once(lambda dt, o=out: log_cb(o), 0)
        if err:
            output_lines.append(err)
            if log_cb:
                Clock.schedule_once(lambda dt, e=err: log_cb(f"[stderr] {e}"), 0)
    client.close()
    return "\n".join(output_lines)

def generate_secret(domain="www.google.com"):
    rand = secrets.token_hex(16)
    domain_hex = domain.encode().hex()
    return "ee" + rand + domain_hex

def build_proxy_url(host, secret, port=443):
    return f"https://t.me/proxy?server={host}&port={port}&secret={secret}"

def build_tg_url(host, secret, port=443):
    return f"tg://proxy?server={host}&port={port}&secret={secret}"

def install_commands(secret, port=443, bot_token="", chat_id="",
                     rotate_days=14, domain="www.google.com"):
    """Возвращает список команд для установки MTProto прокси на VPS."""
    return [
        # Обновление и Docker
        "apt-get update -qq && apt-get install -y -qq docker.io curl ufw || true",
        "systemctl start docker && systemctl enable docker || true",
        # Открываем порт
        f"ufw allow {port}/tcp || true",
        "ufw allow ssh || true",
        # Останавливаем старый контейнер если был
        "docker stop mtproto 2>/dev/null || true",
        "docker rm mtproto 2>/dev/null || true",
        # Запускаем MTProto
        (f"docker run -d --name mtproto --restart=always "
         f"-p {port}:{port} telegrammessenger/proxy:latest "
         f"-p {port} -S {secret}"),
        # Создаём папку
        "mkdir -p /opt/mtproto",
        # Скрипт ротации
        f"""cat > /opt/mtproto/rotate.sh << 'EOF'
#!/bin/bash
SECRET=$(python3 -c "import secrets; r=secrets.token_hex(16); d='{domain}'.encode().hex(); print('ee'+r+d)")
docker stop mtproto 2>/dev/null || true
docker rm mtproto 2>/dev/null || true
docker run -d --name mtproto --restart=always -p {port}:{port} \\
  telegrammessenger/proxy:latest -p {port} -S $SECRET
IP=$(curl -s https://api.ipify.org)
LINK="https://t.me/proxy?server=$IP&port={port}&secret=$SECRET"
echo $SECRET > /opt/mtproto/last_secret.txt
if [ -n "{bot_token}" ] && [ -n "{chat_id}" ]; then
  MSG="🔄 Ротация завершена!%0A🔗 $LINK"
  curl -s "https://api.telegram.org/bot{bot_token}/sendMessage?chat_id={chat_id}&text=$MSG" || true
fi
echo "Done: $LINK"
EOF""",
        "chmod +x /opt/mtproto/rotate.sh",
        # Прописываем cron
        (f"(crontab -l 2>/dev/null | grep -v rotate.sh; "
         f"echo '0 4 */{rotate_days} * * /opt/mtproto/rotate.sh') | crontab -"),
        # Получаем IP
        "curl -s https://api.ipify.org",
    ]

# ─── Главный экран ───────────────────────────────────────
class MainScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.cfg = load_config()
        self._build_ui()

    def _build_ui(self):
        root = BoxLayout(orientation="vertical", spacing=8, padding=12)

        # Заголовок
        title = Label(
            text="🛡 MTProto Manager",
            font_size=22, bold=True,
            color=C_ACCENT,
            size_hint_y=None, height=50,
        )
        root.add_widget(title)

        # Скролл с полями
        sv = ScrollView()
        form = BoxLayout(orientation="vertical", spacing=8,
                         size_hint_y=None, padding=[0, 4])
        form.bind(minimum_height=form.setter("height"))

        def section(text):
            lbl = Label(text=text, font_size=13, color=C_MUTED,
                        size_hint_y=None, height=28,
                        halign="left", text_size=(Window.width - 24, None))
            form.add_widget(lbl)

        # VPS
        section("── VPS ──")
        self.inp_host = styled_input("IP адрес VPS",
                                     text=self.cfg.get("host", ""))
        self.inp_port_ssh = styled_input("SSH порт",
                                         text=self.cfg.get("ssh_port", "22"))
        self.inp_user = styled_input("Логин (root)",
                                     text=self.cfg.get("user", "root"))
        self.inp_pass = styled_input("Пароль SSH", password=True,
                                     text=self.cfg.get("password", ""))

        # MTProto
        section("── MTProto ──")
        self.inp_proxy_port = styled_input("Порт прокси",
                                           text=self.cfg.get("proxy_port", "443"))
        self.inp_domain = styled_input("Fake-TLS домен",
                                       text=self.cfg.get("domain", "www.google.com"))
        self.inp_days = styled_input("Ротация каждые N дней",
                                     text=self.cfg.get("rotate_days", "14"))

        # Telegram
        section("── Telegram ──")
        self.inp_bot = styled_input("Bot Token",
                                    text=self.cfg.get("bot_token", ""))
        self.inp_chat = styled_input("Chat ID канала",
                                     text=self.cfg.get("chat_id", ""))

        for w in [self.inp_host, self.inp_port_ssh, self.inp_user,
                  self.inp_pass, self.inp_proxy_port, self.inp_domain,
                  self.inp_days, self.inp_bot, self.inp_chat]:
            form.add_widget(w)

        sv.add_widget(form)
        root.add_widget(sv)

        # Кнопки
        btn_install = styled_btn("⚡  УСТАНОВИТЬ ПРОКСИ", C_ACCENT, 56)
        btn_install.bind(on_press=self.do_install)

        btn_rotate = styled_btn("🔄  РОТИРОВАТЬ СЕЙЧАС",
                                (0.2, 0.6, 0.4, 1), 48)
        btn_rotate.bind(on_press=self.do_rotate)

        btn_status = styled_btn("📊  СТАТУС",
                                (0.3, 0.3, 0.5, 1), 48)
        btn_status.bind(on_press=self.do_status)

        root.add_widget(btn_install)
        root.add_widget(btn_rotate)
        root.add_widget(btn_status)

        # Лог
        self.log_label = Label(
            text="Лог появится здесь...",
            font_size=12,
            color=C_MUTED,
            size_hint_y=None,
            halign="left",
            text_size=(Window.width - 24, None),
        )
        self.log_label.bind(texture_size=self.log_label.setter("size"))

        log_sv = ScrollView(size_hint=(1, 1))
        log_sv.add_widget(self.log_label)
        root.add_widget(log_sv)

        self.add_widget(root)

    def _save(self):
        self.cfg.update({
            "host": self.inp_host.text.strip(),
            "ssh_port": self.inp_port_ssh.text.strip(),
            "user": self.inp_user.text.strip(),
            "password": self.inp_pass.text.strip(),
            "proxy_port": self.inp_proxy_port.text.strip(),
            "domain": self.inp_domain.text.strip(),
            "rotate_days": self.inp_days.text.strip(),
            "bot_token": self.inp_bot.text.strip(),
            "chat_id": self.inp_chat.text.strip(),
        })
        save_config(self.cfg)

    def log(self, msg):
        old = self.log_label.text if self.log_label.text != "Лог появится здесь..." else ""
        self.log_label.text = (old + "\n" + msg).strip()

    def _get_params(self):
        return (
            self.inp_host.text.strip(),
            self.inp_port_ssh.text.strip() or "22",
            self.inp_user.text.strip() or "root",
            self.inp_pass.text.strip(),
            self.inp_proxy_port.text.strip() or "443",
            self.inp_domain.text.strip() or "www.google.com",
            self.inp_days.text.strip() or "14",
            self.inp_bot.text.strip(),
            self.inp_chat.text.strip(),
        )

    def _show_link(self, host, secret, port):
        tg  = build_tg_url(host, secret, port)
        web = build_proxy_url(host, secret, port)

        # Отправляем в канал если есть бот
        bot = self.inp_bot.text.strip()
        chat = self.inp_chat.text.strip()
        if bot and chat:
            try:
                msg = f"🔗 Новый MTProto прокси!\n{web}"
                requests.get(
                    f"https://api.telegram.org/bot{bot}/sendMessage",
                    params={"chat_id": chat, "text": msg},
                    timeout=10,
                )
                Clock.schedule_once(lambda dt: self.log("✅ Ссылка отправлена в канал!"), 0)
            except Exception as e:
                Clock.schedule_once(lambda dt, er=e: self.log(f"Telegram ошибка: {er}"), 0)

        def show(dt):
            content = BoxLayout(orientation="vertical", spacing=12, padding=12)
            content.add_widget(Label(
                text="✅ Прокси установлен!\n\nСсылка для подключения:",
                color=C_GREEN, font_size=14,
                size_hint_y=None, height=70,
            ))
            ti = TextInput(
                text=tg, multiline=True,
                readonly=True, font_size=12,
                size_hint_y=None, height=80,
                background_color=C_CARD,
                foreground_color=C_TEXT,
            )
            content.add_widget(ti)
            content.add_widget(Label(
                text=web, color=C_MUTED,
                font_size=11, size_hint_y=None, height=50,
            ))
            btn_close = styled_btn("Закрыть", C_ACCENT, 48)
            content.add_widget(btn_close)
            popup = Popup(
                title="Прокси готов",
                content=content,
                size_hint=(0.95, 0.7),
            )
            btn_close.bind(on_press=popup.dismiss)
            popup.open()

        Clock.schedule_once(show, 0)

    # ── Установка ──
    def do_install(self, *a):
        self._save()
        host, ssh_port, user, password, proxy_port, domain, days, bot, chat = self._get_params()
        if not host or not password:
            self.log("❌ Укажи IP и пароль VPS")
            return

        self.log("🔌 Подключаюсь к серверу...")
        secret = generate_secret(domain)

        def run():
            try:
                cmds = install_commands(
                    secret=secret,
                    port=int(proxy_port),
                    bot_token=bot,
                    chat_id=chat,
                    rotate_days=int(days),
                    domain=domain,
                )
                out = ssh_exec(host, ssh_port, user, password, cmds,
                               log_cb=self.log)
                # Последняя строка — IP
                real_ip = out.strip().split("\n")[-1].strip()
                if not real_ip:
                    real_ip = host
                Clock.schedule_once(
                    lambda dt: self.log(f"✅ Готово! IP: {real_ip}"), 0)
                self._show_link(real_ip, secret, int(proxy_port))
            except Exception as e:
                Clock.schedule_once(
                    lambda dt, er=e: self.log(f"❌ Ошибка: {er}"), 0)

        threading.Thread(target=run, daemon=True).start()

    # ── Ротация ──
    def do_rotate(self, *a):
        self._save()
        host, ssh_port, user, password, proxy_port, domain, days, bot, chat = self._get_params()
        if not host or not password:
            self.log("❌ Укажи IP и пароль VPS")
            return

        self.log("🔄 Запускаю ротацию...")

        def run():
            try:
                out = ssh_exec(host, ssh_port, user, password,
                               ["/opt/mtproto/rotate.sh"],
                               log_cb=self.log)
                Clock.schedule_once(
                    lambda dt: self.log("✅ Ротация завершена!"), 0)
            except Exception as e:
                Clock.schedule_once(
                    lambda dt, er=e: self.log(f"❌ Ошибка: {er}"), 0)

        threading.Thread(target=run, daemon=True).start()

    # ── Статус ──
    def do_status(self, *a):
        self._save()
        host, ssh_port, user, password, proxy_port, *_ = self._get_params()
        if not host or not password:
            self.log("❌ Укажи IP и пароль VPS")
            return

        self.log("📊 Проверяю статус...")

        def run():
            try:
                out = ssh_exec(host, ssh_port, user, password, [
                    "docker ps --filter name=mtproto --format '{{.Status}}'",
                    "cat /opt/mtproto/last_secret.txt 2>/dev/null || echo 'нет'",
                    "curl -s https://api.ipify.org",
                ], log_cb=self.log)
                Clock.schedule_once(
                    lambda dt: self.log("✅ Статус получен"), 0)
            except Exception as e:
                Clock.schedule_once(
                    lambda dt, er=e: self.log(f"❌ Ошибка: {er}"), 0)

        threading.Thread(target=run, daemon=True).start()


class MTProtoApp(App):
    def build(self):
        sm = ScreenManager()
        sm.add_widget(MainScreen(name="main"))
        return sm


if __name__ == "__main__":
    MTProtoApp().run()
