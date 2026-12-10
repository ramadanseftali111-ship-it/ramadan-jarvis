; RAMADAN J.A.R.V.I.S. — Windows installer (NSIS 3, built on Linux by scripts/build-win.sh)
; makensis -DVERSION=1.0.0 -DAPPDIR=<win-unpacked> -DOUTFILE=<setup.exe> -DICON=<icon.ico> installer.nsi
; Per-user install (no admin prompt): %LOCALAPPDATA%\Programs\JARVIS. User data (%APPDATA%\JARVIS) is never touched.
; Silent update mode (used by the in-app updater):  JARVIS-Setup-x.y.z.exe /S /UPDATE  → closes JARVIS, upgrades, relaunches.
Unicode true
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "FileFunc.nsh"

!define APPNAME "RAMADAN J.A.R.V.I.S."
!define EXE "JARVIS.exe"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\RAMADAN-JARVIS"

Name "${APPNAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\JARVIS"
InstallDirRegKey HKCU "${UNINST_KEY}" "InstallLocation"
RequestExecutionLevel user
BrandingText "${APPNAME} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1055 "ProductName" "${APPNAME}"
VIAddVersionKey /LANG=1055 "FileDescription" "${APPNAME} Kurulum"
VIAddVersionKey /LANG=1055 "CompanyName" "Ramadan"
VIAddVersionKey /LANG=1055 "LegalCopyright" "(c) 2026 Ramadan"
VIAddVersionKey /LANG=1055 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1055 "ProductVersion" "${VERSION}"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"

; optional Authenticode signing (scripts/build-win.sh -DSIGN=<sign-file.sh>): installer + generated uninstaller
!ifdef SIGN
  !finalize '"${SIGN}" "%1"' = 0
  !uninstfinalize '"${SIGN}" "%1"' = 0
!endif
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "JARVIS'i şimdi başlat"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Turkish"

Var UPDATE

Function .onInit
  StrCpy $UPDATE "0"
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/UPDATE" $R1
  IfErrors +3
    StrCpy $UPDATE "1"
    Sleep 1500 ; let the running app finish quitting
  nsExec::Exec 'taskkill /IM ${EXE} /F' ; a running JARVIS would lock its files
  Pop $0
FunctionEnd

Section "JARVIS" SecMain
  SetOutPath "$INSTDIR"
  File /r "${APPDIR}\*.*"
  WriteUninstaller "$INSTDIR\Kaldir.exe"
  ; desktop + Start menu shortcuts, both bound to the JARVIS icon embedded in JARVIS.exe
  CreateShortcut "$DESKTOP\JARVIS.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}" 0 SW_SHOWNORMAL "" "${APPNAME}"
  CreateDirectory "$SMPROGRAMS\JARVIS"
  CreateShortcut "$SMPROGRAMS\JARVIS\JARVIS.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}" 0 SW_SHOWNORMAL "" "${APPNAME}"
  CreateShortcut "$SMPROGRAMS\JARVIS\JARVIS'i Kaldır.lnk" "$INSTDIR\Kaldir.exe" "" "$INSTDIR\Kaldir.exe" 0
  ; Settings > Apps entry
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "Ramadan"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Kaldir.exe"'
  WriteRegStr HKCU "${UNINST_KEY}" "QuietUninstallString" '"$INSTDIR\Kaldir.exe" /S'
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" $0
SectionEnd

Function .onInstSuccess
  StrCmp $UPDATE "1" 0 +2
    Exec '"$INSTDIR\${EXE}"' ; silent update: reopen JARVIS
FunctionEnd

Section "Uninstall"
  nsExec::Exec 'taskkill /IM ${EXE} /F'
  Pop $0
  Delete "$DESKTOP\JARVIS.lnk"
  RMDir /r "$SMPROGRAMS\JARVIS"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${UNINST_KEY}"
  ; %APPDATA%\JARVIS (server address, sign-in) is kept on purpose; JARVIS memory and settings live on the server.
SectionEnd
