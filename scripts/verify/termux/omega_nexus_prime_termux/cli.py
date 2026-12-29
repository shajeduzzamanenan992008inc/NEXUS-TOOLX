"""omega-nexus-prime-termux — Termux par Omega Nexus Prime: chat + voice + phone control (Gemini)."""
import argparse
import contextlib
import getpass
import sys

from . import __version__, config, lang, remote, tools

_DEVICE = {"termux": "unke Android phone (Termux) par", "linux": "unke Linux computer par"}
BASE_PROMPT = (
    "Tum Omega Nexus Prime ho — user ki friendly, smart AI assistant jo {device} chal rahi ho. "
    "Chhote, natural jawab do (voice mein bolne layak). Device ka koi kaam ho (jo tools diye gaye hain: battery, app kholna, "
    "volume, brightness, clipboard, URL, notification{phone_extra}) to turant sahi tool call karo — bas bolo mat. "
    "Kabhi andaza mat lagao; tool na ho ya fail ho to sach batao. "
    "Default style Hinglish hai jab tak user koi aur language na chune."
)


def system_prompt():
    cfg = config.load()
    s = BASE_PROMPT.format(device=_DEVICE[tools.BACKEND], phone_extra=", torch, SMS, call, location" if tools.BACKEND == "termux" else "")
    if cfg.get("user_name"):
        s += f"\nUser ka naam {cfg['user_name']} hai — kabhi-kabhi naam se bulao."
    s += lang.prompt_block(cfg.get("language", "auto"))
    return s


def ai_client():
    """The desktop link, if the user set one. One AI, not a second one."""
    return remote.RemoteAI.from_config()


def ask(history, text, on_tool=None):
    """Ek user message -> Omega Nexus Prime ka jawab.

    The phone is a client of the desktop's canonical AI. Without a link it
    fails closed instead of creating a second provider path on the handset.
    """
    client = ai_client()
    if not client.configured():
        return ("❌ Desktop AI link set nahi hai. Chat ke liye OMEGA Connect chala kar "
                "`omega-nexus-prime-termux --link URL --link-token TOKEN` set karo.")
    try:
        result = client.handle(text)
    except remote.RemoteError as e:
        return f"❌ Desktop AI se baat nahi hui: {e}"
    if not result.get("ok"):
        return f"❌ {result.get('error') or 'desktop AI ne jawab nahi diya'}"
    answer = str(result.get("text") or "").strip() or "Ho gaya."
    history.append({"role": "user", "parts": [{"text": text}]})
    history.append({"role": "model", "parts": [{"text": answer}]})
    del history[:-12]
    return answer


def _confirm(msg):
    try:
        return input(f"⚠️  {msg} [y/N]: ").strip().lower() in ("y", "yes", "haan", "ha")
    except EOFError:
        return False


def setup():
    print("Omega Nexus Prime Termux setup (desktop link chat ke liye; Gemini key Live voice ke liye)")
    key = getpass.getpass("Gemini Live voice API key (optional): ").strip()
    if key:
        config.set_("api_key", key)
    name = input("Aapka naam (optional): ").strip()
    if name:
        print(tools.set_user_name(name))
    print("Language: naam likho (jaise Hindi, English, Tamil, Spanish) ya Enter = Hinglish.")
    lang_name = input("Language: ").strip()
    if lang_name:
        print(tools.set_language(lang_name))
    print("✓ Setup ho gaya. Ab `omega-nexus-prime-termux` chalao.")


def make_alias():
    """`omega_nexus_prime` likhne se phone UI khule — ~/.bashrc / ~/.zshrc mein alias."""
    from pathlib import Path
    line = "alias omega_nexus_prime='omega-nexus-prime-termux web'"
    done = []
    for rc in (".bashrc", ".zshrc"):
        p = Path.home() / rc
        try:
            txt = p.read_text(encoding="utf-8") if p.exists() else ""
            if line not in txt:
                p.write_text(txt + (chr(10) if txt and not txt.endswith(chr(10)) else "") + line + chr(10), encoding="utf-8")
            done.append(rc)
        except Exception as e:
            print(f"{rc}: {e}")
    print("✅ Alias bana diya (" + ", ".join(done) + "). Termux band karke dobara kholo, phir sirf ye likho:  omega_nexus_prime")
    return 0


def list_languages():
    for c, e, n in lang.LANGUAGES:
        print(f"{c:8} {e} — {n}" if e != n else f"{c:8} {e}")


def chat(voice=False):
    tools.CONFIRM = _confirm
    client = ai_client()
    if not client.configured():
        print("Desktop AI link set nahi hai. Pehle `omega-nexus-prime-termux --link URL --link-token TOKEN` chalao.")
        return 1
    if voice and not config.api_key():
        print("Gemini Live voice ke liye API key chahiye.")
        setup()
        if not config.api_key():
            return 1
    print(f"🔗 Desktop AI: {client.describe()}")
    if voice and not tools.STT_OK:
        print("ℹ️  Linux par mic se sunna abhi nahi hai — text se likho, Omega Nexus Prime bolkar jawab degi (espeak-ng chahiye).")
    cfg = config.load()
    who = cfg.get("user_name") or ""
    print(f"Omega Nexus Prime Termux {__version__} — {'voice' if voice else 'chat'} mode. 'exit' ya Ctrl+C se band.")
    history = []
    try:
        greet = ask(history, "Mujhe chhota sa greeting do." + (f" Mera naam {who} hai." if who else ""))
        print(f"Omega Nexus Prime: {greet}")
        if voice:
            tools.tts(greet, cfg.get("language", ""))
        while True:
            if voice and tools.STT_OK:
                print("🎤 Boliye...")
                text = tools.stt()
                if not text:
                    continue
                print(f"Aap: {text}")
            else:
                text = input("Aap: ").strip()
            if not text:
                continue
            if text.lower() in ("exit", "quit", "q", "bye"):
                break
            try:
                reply = ask(history, text)
                print(f"Omega Nexus Prime: {reply}")
                if voice:
                    tools.tts(reply, config.get("language", ""))
            except Exception as exc:
                print(f"❌ {exc}")
    except (KeyboardInterrupt, EOFError):
        print()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="omega-nexus-prime-termux", description="Omega Nexus Prime AI assistant for Termux (Android) and Linux")
    ap.add_argument("command", nargs="?", choices=["web", "chat", "alias", "setup"], help="web = phone UI (browser), chat = terminal chat, alias = `omega_nexus_prime` shortcut banao")
    ap.add_argument("--port", type=int, default=8765, help="web UI ka port (default 8765)")
    ap.add_argument("--no-open", action="store_true", help="web UI browser mein khud na kholo")
    ap.add_argument("--setup", action="store_true", help="API key, naam, language set karo")
    ap.add_argument("--voice", action="store_true", help="mic se suno aur bolkar jawab do (Termux:API chahiye)")
    ap.add_argument("--language", "-l", metavar="NAME", help="language set karo (jaise Tamil, Spanish, auto)")
    ap.add_argument("--languages", action="store_true", help="saari languages dikhao")
    ap.add_argument("--name", metavar="NAAM", help="apna naam set karo")
    ap.add_argument("--ask", metavar="TEXT", help="ek sawaal puchho aur band")
    ap.add_argument("--link", metavar="URL", help="desktop AI ka gateway URL (jaise http://192.168.1.5:8765)")
    ap.add_argument("--link-token", metavar="TOKEN", help="gateway ka token (desktop se)")
    ap.add_argument("--link-device", metavar="ID", help="paired device id (token ki jagah)")
    ap.add_argument("--link-secret", metavar="SECRET", help="paired device secret")
    ap.add_argument("--unlink", action="store_true", help="desktop link hatao (chat band ho jayega)")
    ap.add_argument("--link-status", action="store_true", help="desktop link chal raha hai ya nahi")
    ap.add_argument("--version", action="store_true")
    for _s in (sys.stdout, sys.stderr):                 # Windows cp1252 console par bhi Hindi/Tamil crash na kare
        with contextlib.suppress(Exception):
            _s.reconfigure(errors="replace")
    a = ap.parse_args(argv)
    if a.version:
        print(__version__)
        return 0
    if a.languages:
        list_languages()
        return 0
    if a.setup or a.command == "setup":
        setup()
        return 0
    if a.command == "alias":
        return make_alias()
    if a.unlink:
        for key in ("gateway_url", "gateway_token", "gateway_device_id", "gateway_device_secret"):
            config.set_(key, "")
        print("✅ Desktop link hata diya — desktop link না দেওয়া পর্যন্ত AI chat বন্ধ থাকবে।")
        return 0
    if a.link:
        config.set_("gateway_url", a.link.rstrip("/"))
        if a.link_token:
            config.set_("gateway_token", a.link_token)
        if a.link_device:
            config.set_("gateway_device_id", a.link_device)
        if a.link_secret:
            config.set_("gateway_device_secret", a.link_secret)
        client = ai_client()
        if client.available(refresh=True):
            print(f"✅ Desktop link chal raha hai: {client.describe()}")
        else:
            print("⚠️ Link save ho gaya, par desktop abhi jawab nahi de raha (gateway chalu hai?)")
        return 0
    if a.link_status:
        client = ai_client()
        if not client.configured():
            print("Desktop link set nahi hai — AI chat available nahi.")
        elif client.available(refresh=True):
            print(f"✅ Desktop AI reachable: {client.describe()}")
        else:
            print(f"❌ Link set hai par desktop nahi mila: {client.base_url}")
        return 0
    if a.name:
        print(tools.set_user_name(a.name))
    if a.language:
        print(tools.set_language(a.language))
    if a.name or a.language:
        return 0
    if a.ask:
        tools.CONFIRM = _confirm
        if not ai_client().configured():
            print("❌ Desktop AI link set nahi hai. Pehle `--link URL --link-token TOKEN` set karo.")
            return 1
        print(ask([], a.ask))
        return 0
    if a.command == "web" or (a.command is None and not a.voice and tools.BACKEND == "termux"):
        from . import web
        if not config.api_key():
            print("Gemini Live voice ke liye API key optional hai; typed chat ke liye desktop link chahiye.")
        return web.serve(a.port, open_browser=not a.no_open)
    return chat(a.voice)


if __name__ == "__main__":
    sys.exit(main())
