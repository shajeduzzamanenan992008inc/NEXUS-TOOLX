#!/data/data/com.termux/files/usr/bin/sh
# Omega Nexus Prime boot entry — ~/.termux/boot/00-omega_nexus_prime naam se rakho (chmod +x).
# Reboot pe Termux:Boot ise khud chalayega: wake-lock + agent background me.
termux-wake-lock
nohup bash "$HOME/omega_nexus_prime_run.sh" >/dev/null 2>&1 &
