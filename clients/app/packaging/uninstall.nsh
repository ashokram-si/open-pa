; What the uninstaller does before it removes files (Tauri's installer.nsi
; inserts this). The user's keys and history stay unless the user says yes to
; each question; a silent or passive uninstall and an update ask nothing and
; delete neither. The template's own "delete the application data" box counts
; as a yes for the history. Checked in tests/test_windows_installer.py.

!define OPENPA_DUTCH 1043

!macro NSIS_HOOK_PREUNINSTALL
  ; Asks to close a running Open PA. Its brain ends with it (a Windows job).
  !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"

  ; Wait until the brain's Python is gone: while it runs its file can't be
  ; opened for writing. At most 10 seconds.
  StrCpy $R1 0
  ${Do}
    ${IfNot} ${FileExists} "$INSTDIR\brain\python\python.exe"
      ${ExitDo}
    ${EndIf}
    ClearErrors
    FileOpen $R0 "$INSTDIR\brain\python\python.exe" a
    ${IfNot} ${Errors}
      FileClose $R0
      ${ExitDo}
    ${EndIf}
    IntOp $R1 $R1 + 1
    ${If} $R1 >= 20
      ${If} $PassiveMode <> 1
        ${If} $LANGUAGE = ${OPENPA_DUTCH}
          MessageBox MB_OK|MB_ICONEXCLAMATION "Een deel van Open PA draait nog. Start de computer opnieuw op en verwijder Open PA daarna nog eens." /SD IDOK
        ${Else}
          MessageBox MB_OK|MB_ICONEXCLAMATION "A part of Open PA is still running. Restart the computer, then uninstall Open PA again." /SD IDOK
        ${EndIf}
      ${EndIf}
      Abort
    ${EndIf}
    Sleep 500
  ${Loop}

  ${If} $UpdateMode <> 1
    ${If} $PassiveMode <> 1
    ${AndIf} $DeleteAppDataCheckboxState <> 1
      ${If} $LANGUAGE = ${OPENPA_DUTCH}
        StrCpy $R0 "Ook je geschiedenis verwijderen? Dat zijn je taken, notities, instellingen, spraakmodellen en alles om wijzigingen ongedaan te maken. Dit kan niet worden teruggedraaid."
      ${Else}
        StrCpy $R0 "Delete your history too? That is your tasks, notes, settings, speech models and everything needed to undo changes. This can't be undone."
      ${EndIf}
      MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 $R0 /SD IDNO IDNO openpa_keep_history
      StrCpy $DeleteAppDataCheckboxState 1
      openpa_keep_history:
    ${EndIf}
    ${If} $DeleteAppDataCheckboxState = 1
      StrCpy $R1 1
      ExecWait '"$INSTDIR\${MAINBINARYNAME}.exe" --forget history' $R1
      ${If} $R1 <> 0
      ${AndIf} $PassiveMode <> 1
        ${If} $LANGUAGE = ${OPENPA_DUTCH}
          MessageBox MB_OK|MB_ICONEXCLAMATION "Niet alles kon worden verwijderd. Kijk in de map .openpa in je gebruikersmap." /SD IDOK
        ${Else}
          MessageBox MB_OK|MB_ICONEXCLAMATION "Not everything could be deleted. Look in the folder .openpa in your user folder." /SD IDOK
        ${EndIf}
      ${EndIf}
    ${EndIf}
    ${If} $PassiveMode <> 1
      ${If} $LANGUAGE = ${OPENPA_DUTCH}
        StrCpy $R0 "Ook de AI-sleutels verwijderen die Open PA in Windows Referentiebeheer heeft bewaard?"
      ${Else}
        StrCpy $R0 "Delete the AI keys that Open PA saved in Windows Credential Manager too?"
      ${EndIf}
      MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 $R0 /SD IDNO IDNO openpa_keep_keys
      StrCpy $R1 1
      ExecWait '"$INSTDIR\${MAINBINARYNAME}.exe" --forget keys' $R1
      ${If} $R1 <> 0
        ${If} $LANGUAGE = ${OPENPA_DUTCH}
          MessageBox MB_OK|MB_ICONEXCLAMATION "Niet alle sleutels konden worden verwijderd. Kijk in Referentiebeheer naar io.github.ashokram-si.openpa." /SD IDOK
        ${Else}
          MessageBox MB_OK|MB_ICONEXCLAMATION "Not every key could be deleted. Look in Credential Manager for io.github.ashokram-si.openpa." /SD IDOK
        ${EndIf}
      ${EndIf}
      openpa_keep_keys:
    ${EndIf}
  ${EndIf}
!macroend
