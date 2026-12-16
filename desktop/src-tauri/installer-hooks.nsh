; RAMADAN J.A.R.V.I.S. NSIS installer hooks.
; Keeps exactly ONE desktop shortcut: repeated installs/updates used to leave
; numbered duplicates (RAMADAN JARVIS1.lnk, ...) because the existing shortcut
; was never removed before a new one was created.

!macro NSIS_HOOK_POSTINSTALL
  Delete "$DESKTOP\RAMADAN JARVIS*.lnk"
  !ifdef MAINBINARYNAME
    CreateShortcut "$DESKTOP\RAMADAN JARVIS.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
  !else
    CreateShortcut "$DESKTOP\RAMADAN JARVIS.lnk" "$INSTDIR\ramadan-jarvis.exe"
  !endif
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  Delete "$DESKTOP\RAMADAN JARVIS*.lnk"
!macroend
