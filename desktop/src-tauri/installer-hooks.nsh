; RAMADAN J.A.R.V.I.S. NSIS installer hooks.
; Adds a real desktop shortcut for the per-user install and removes it on uninstall.
; Included by Tauri via bundle.windows.nsis.installerHooks.

!macro NSIS_HOOK_POSTINSTALL
  !ifdef MAINBINARYNAME
    CreateShortcut "$DESKTOP\RAMADAN J.A.R.V.I.S..lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
  !else
    CreateShortcut "$DESKTOP\RAMADAN J.A.R.V.I.S..lnk" "$INSTDIR\ramadan-jarvis.exe"
  !endif
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  Delete "$DESKTOP\RAMADAN J.A.R.V.I.S..lnk"
!macroend
