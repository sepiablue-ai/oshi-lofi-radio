@echo off
rem Same as start_oshi_lofi.bat, but other devices on the same LAN can open the app too.
rem The app has no login: anyone on the LAN can operate it (including quitting it).
rem ComfyUI itself stays on 127.0.0.1.
call "%~dp0start_oshi_lofi.bat" --app-host 0.0.0.0 %*
