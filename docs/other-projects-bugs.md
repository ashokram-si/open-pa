# Bugs seen in three other projects

Checked on 27 December 2026. We read the bug lists of OpenUltron, OpenJarvis and NOCA and looked for the same kind of failure in Open PA.

Numbers are written "OpenJarvis 123". They are issue numbers in that project, or pull requests where it says so.

## Totals

| Project | Issues read | Describe a failure | Could happen in an app like ours |
|---|---|---|---|
| OpenUltron | 92 | 59 | 54 |
| OpenJarvis | 418 | 325 | 245 |
| NOCA | 134 | 95 | 73 |
| Total | 644 | 479 | 372 |

We also went through the merged pull requests and kept 187 that fix this kind of failure. NOCA 162 to 169 were filed again as 171 to 179, so both are counted.

## What we found and fixed

| Problem in Open PA | Seen in | Test |
|---|---|---|
| A yes could press another button when the window changed while the question was open | OpenUltron pull request 169, NOCA 80, 87 | test_approval_target_moved.py |
| A press that the app took but did not answer could be sent twice (Mac), or was called failed (Windows) | NOCA 190 | OpenMenuPickTests, a_press_that_timed_out_may_have_run |
| The last half line of a reply cut by a lost connection could run | NOCA 147 | test_reply_cut_by_connection.py |
| An unusual line sign inside a reply could split a line | OpenJarvis pull request 1495 | test_reply_cut_by_connection.py |
| Some keys, private keys, cookies and passwords were not hidden in saved text | OpenUltron pull request 246 | test_redact_more_shapes.py, BrainLaunchTests |
| A key pasted with quotes or spaces was refused, and Google's answer to a wrong key was unclear | OpenJarvis 1192, OpenUltron 355, 364 | test_key_paste_mistakes.py |
| An error sent as a good answer looked like an empty reply | OpenJarvis 970 | test_reply_cut_by_connection.py |
| A reply in another language was read by an English voice | OpenUltron 160, 189, OpenJarvis 1302 | SpokenReplyTests; still needs listening on a real Mac |

## Still open

- **Risk of an unknown button (OpenJarvis 1604).** On the main branch the AI's score can still let an unknown button run. The fixed always-ask rules hold. The undo work changes this: anything unknown asks.
- **Speech can go to another company (kind of OpenJarvis 532).** With no key for the chosen speech service, voice goes to the company of the main AI. Only a start-up note says so. Logged as OPA-voice-2; not fixed in this branch.
- **Unsigned Windows files.** Windows can warn about them or block them. Signing needs a certificate.

## All classes

A verdict is for the whole class, not for each issue in it. "Not present" means we read our code and the named tests cover the rule. "Needs a real device" means the rules are tested but a real microphone, screen or Windows PC was not used. "Branch undo-brain" and "branch providers" mean the code was not on the main branch on this date.

| Class | Seen in | Verdict | Where and why | Tests |
|---|---|---|---|---|
| A yes used for something else | OpenUltron pull requests 56, 169<br>NOCA 80, 87 | fixed | src/openpa/server/dispatch.py yes_outdated. The target could change while the question was open. | test_approval_target_moved.py |
| A risky action runs without a question | OpenUltron 30; pull requests 84, 87, 99, 203<br>OpenJarvis 836; pull requests 639, 1312, 1415 | not present | Fixed rules in src/openpa/safety/gate.py run before every action; only a real true counts as a yes (server/session.py). | test_gate_always_ask.py, test_kinds_seen_elsewhere.py, test_safety_timeout_never_yes.py |
| Wrong words taken as a yes | OpenUltron 81; pull requests 60, 107, 108, 112, 148<br>OpenJarvis pull requests 1127 | not present | src/openpa/server/dispatch.py drive_answer takes only whole known answers, and a question ends after 60 seconds as a no. Open PA has no check of whose voice it is (gap OPA-oth-7); branch undo-brain: a spoken yes is not enough for a final action. | test_safety_timeout_never_yes.py, branch undo-brain: test_a_voice_cannot_approve_what_cannot_be_undone |
| A question that can never be answered | OpenJarvis 196, 1373<br>NOCA 106 | not present | Every client that acts can answer; without an answer it is a no with a reason. | test_safety_timeout_never_yes.py, test_gate_always_ask.py |
| The AI model decides how risky its own action is | OpenJarvis 1604 | partly present | On main an unknown button may run when the risk score is low; the fixed always-ask rules still hold. Fixed in branch undo-brain (OPA-undo-7): unknown things ask, and the model can only make it stricter. | branch undo-brain: test_a_model_that_says_safe_changes_nothing, branch undo-brain: test_an_unknown_button_asks_and_says_what_it_would_press |
| Text on a page steers the assistant | OpenJarvis 224; pull requests 599, 1003, 1201, 1295, 1410 | not present | Screen text is marked as untrusted (src/openpa/brain/prompt.py) and the fixed rules apply whatever the model says. A model can still be fooled into a harmless wrong step; branch undo-brain: new addresses and apps ask. | test_elements.py, test_confirm_recall.py, branch undo-brain: test_an_address_from_the_screen_does_not_become_a_recipient |
| Text run as a command | OpenUltron pull requests 258<br>OpenJarvis 216, 1527, 1571; pull requests 1002, 1004 | not present | No shell or eval in src/openpa; `open` takes only apps, plain folders and http, https or mailto links (app/Sources/OpenPACore/OpenTarget.swift). | test_no_shell_and_no_eval, test_safety_tasks_capture.py |
| A file path that leaves its folder | OpenJarvis 960, 962; pull requests 1334, 1428 | not present | Main has no file commands. branch undo-brain: src/openpa/undo/files.py follows links first and stays inside the named folder. | branch undo-brain: test_stays_inside_the_named_folder, branch undo-brain: test_a_folder_swapped_for_a_link_stops_undo |
| A web request sent to a private address | OpenJarvis 965; pull requests 76, 327, 1001<br>NOCA 210 | not present | Open PA fetches no address that a page or model gives it. Update downloads stay on the release host. | test_redirect_to_foreign_host_refused |
| A local server open to others | OpenUltron pull requests 259<br>OpenJarvis 217, 221, 222, 265, 266, 461, 758, 770, 1172, 1396; pull requests 53, 152, 818, 866, 1005, 1014<br>NOCA 100 | not present | src/openpa/server/__init__.py: this computer only, no web page may connect, owner check. src/openpa/mcp/__init__.py: a token is needed. | test_a_web_page_cannot_connect_to_the_brain, test_a_wrong_token_of_any_kind_is_refused, test_serve_bind.py, test_brain_rejects_browser_origins_and_bad_handshakes |
| Files overwritten or deleted | OpenJarvis 772; pull requests 1374, 1411, 1469, 1495 | not present | Main has no file commands. branch undo-brain: never overwrites and uses the Trash. | branch undo-brain: test_nothing_is_ever_overwritten, branch undo-brain: test_undo_never_overwrites_newer_work, branch undo-brain: test_killed_during_a_hundred_moves_loses_nothing |
| Keys or private text shown or saved | OpenUltron pull requests 246<br>OpenJarvis 220, 561, 992, 1171, 1573; pull requests 1133, 1144 | fixed | src/openpa/redact.py; app/Sources/OpenPACore/BrainLaunch.swift. More key shapes, private keys, cookies and passwords are hidden. | test_redact_more_shapes.py, test_redact.py, BrainLaunchTests redactHidesOtherKeysCookiesAndPasswords |
| Data sent without asking | OpenUltron pull requests 287<br>OpenJarvis 653, 791; pull requests 421, 1064, 1314, 1390 | not present | No usage reporting. Services in use are named. | test_hosted_services_disclosed_1250.py |
| Hiding keys damages ordinary text | OpenJarvis pull requests 1069<br>NOCA 65 | not present | src/openpa/redact.py leaves versions, addresses and file names alone. | test_ordinary_text_stays_as_it_was |
| Stop does not stop | OpenUltron 237, 250; pull requests 153, 290<br>OpenJarvis 784, 1173; pull requests 1274<br>NOCA 72 | not present | src/openpa/brain/loop.py checks stop every 0.1 s, also while the model is silent. | test_stop_before_send.py, test_stream_stop.py, StopLabelTests, Rust a_stop_mid_line_ends_typing_within_one_pause |
| An action that timed out is called failed and done again | OpenUltron pull requests 156, 321<br>OpenJarvis 573, 749, 750, 1332<br>NOCA 190, 208 | fixed | app/Sources/OpenPAClient/Executor.swift axPerform; clients/windows/src/uia.rs act_error. A press the app took but did not answer could be sent twice. | OpenMenuPickTests, a_press_that_timed_out_may_have_run, test_unacknowledged_never_resends.py |
| A cut reply taken as whole | OpenJarvis 378; pull requests 1381<br>NOCA 139, 147, 150, 207; pull requests 39 | fixed | src/openpa/providers/_http.py. The last half line of a cut reply could run, and an unusual line sign inside the text could split a line. | test_reply_cut_by_connection.py |
| Said done when it was not | OpenUltron 292, 352; pull requests 163<br>OpenJarvis 778, 835, 946; pull requests 137, 1072, 1255<br>NOCA 74, 91, 115, 116, 120, 162, 171, 185, 191 | not present | A finished task is checked, an unanswered action is said to be unknown, and typing on Windows is read back. | test_done_check_retry.py, test_unacknowledged_command.py, test_step_done_timeout_does_not_report_success_or_repeat_an_action, Rust verify_typed_catches_silent_drops_without_leaking_text |
| Good or bad key reported wrongly | OpenUltron 309, 344, 347, 355, 364; pull requests 80<br>OpenJarvis 409, 1192, 1228 | fixed | src/openpa/config.py clean_key; src/openpa/providers/base.py next_step. Quotes and spaces around a pasted key, and Google's answer to a wrong key. | test_key_paste_mistakes.py |
| An answer in an unexpected form | OpenUltron pull requests 136, 149, 192<br>OpenJarvis 55, 201, 276, 382, 386, 414, 426, 491, 676, 707, 751, 947, 970, 1019, 1087, 1088; pull requests 69, 139, 511, 578, 823, 1047, 1588<br>NOCA 66, 75, 112, 125, 163, 172, 198, 211, 213; pull requests 82 | fixed | src/openpa/providers/_http.py _sse_data. An error sent as a good answer looked like an empty reply. The other forms were already handled. | test_reply_cut_by_connection.py, test_model_errors.py, test_gemini_stream_errors.py, test_reply_thinking.py |
| No spoken reply, or the wrong voice | OpenUltron 160, 306; pull requests 229<br>OpenJarvis 662, 971, 1077, 1211; pull requests 1048, 1145, 1157, 1355 | fixed, needs a real device | app/Sources/OpenPAClient/Speech.swift voiceLanguage. A reply in another language was read by an English voice. Needs listening on a real Mac. Whether a voice reads formatting signs aloud was not checked. | SpokenReplyTests |
| An unexpected or missing value crashes the task | OpenUltron 304, 339; pull requests 31, 231<br>OpenJarvis 297, 390, 607, 719, 948; pull requests 173, 637, 640, 1388, 1494 | not present | Malformed messages are refused and the task goes on. | test_server.py, test_unreadable_reply_retry.py |
| Another AI used, or a bill, without telling | OpenJarvis 70, 95, 335, 520, 532, 699, 773; pull requests 143, 671, 1131, 1316 | partly present | src/openpa/providers/__init__.py get_provider: an unknown name is an error, never another AI. But without a key for the chosen speech service, voice goes to the company of the main AI, and only a start-up note says so (src/openpa/cli.py serve_notes): OPA-voice-2, being fixed by others. A free OpenRouter key starts on a paid model: OPA-ai-10, being fixed in branch providers. | test_an_unknown_provider_is_an_error_not_another_provider, test_spec_errors.py |
| The chosen AI is not the one used | OpenUltron 120; pull requests 57<br>OpenJarvis 73, 477, 524, 575, 713, 759, 775, 918, 942, 943, 944, 1187, 1226, 1227, 1276, 1328; pull requests 138, 170, 204, 213, 427, 463, 1016, 1349 | not present | src/openpa/providers/__init__.py uses the name as given. | test_a_local_model_is_never_sent_elsewhere_by_its_name, test_a_key_for_another_server_never_goes_to_ollama |
| Limits and busy servers | OpenUltron 308, 312, 319, 371<br>NOCA 138, 145, 188 | not present | One retry before any step ran, waiting at most 5 s, then a clear next step. A long limit still ends the task (OPA-ai-12, branch providers). | test_model_blip_retry.py, test_done_check_retry.py |
| Too much text for the model | OpenJarvis 159, 608; pull requests 111, 407, 744, 1298, 1300<br>NOCA 140, 141, 161 | not present | Only the last few tasks and one picture per step are sent. | test_cli_task_history.py |
| Local AI not found | OpenUltron 221; pull requests 233<br>OpenJarvis 245, 544, 1197, 1593; pull requests 1432 | not present | src/openpa/cli.py doctor says what is missing. | test_doctor_local_servers.py |
| Local model missing or downloaded without asking | OpenUltron 216, 359, 381<br>OpenJarvis 129, 605, 1214, 1398; pull requests 446, 1007 | not present | Main never downloads one and names the missing model. branch providers: it asks first and shows the size. | test_model_errors.py |
| State after a crash | OpenJarvis 765, 781, 1062, 1075; pull requests 1492<br>NOCA 126, 128 | not present | src/openpa/safety/acting.py: the lock ends with the program. branch undo-brain: an interrupted task can be undone or kept. | test_acting_lock.py, branch undo-brain: test_a_kill_at_every_write_can_be_undone_or_kept |
| Two copies running | OpenUltron 157; pull requests 269<br>OpenJarvis 48, 455, 505, 1021, 1323, 1565; pull requests 630, 924 | not present | src/openpa/safety/acting.py lets one act at a time; a busy port is explained; the Mac app gives no key to a brain it did not start. Two copies of the Mac app itself were not tried. | test_a_second_holder_is_refused_and_the_lock_is_let_go, test_serve_explains_a_busy_port_on_any_platform, BrainProcessTests userRunBrainGetsNoKeys |
| Programs left behind | OpenUltron 173, 340; pull requests 114<br>OpenJarvis 753, 1061, 1476; pull requests 681, 687, 710, 993, 1050<br>NOCA 184; pull requests 27 | not present | src/openpa/cli.py OPENPA_EXIT_WITH_APP and the closed pipe end the brain with the app. | test_serve_sigterm.py, BrainProcessTests brainExitsWhenTheAppGoesAway |
| Saved data damaged by two writers | OpenUltron pull requests 35<br>OpenJarvis 179, 560, 721, 755, 756, 779, 927, 1137, 1189; pull requests 89, 163, 654<br>NOCA 88, 148, 165, 174 | not present | src/openpa/tasks/__init__.py; branch undo-brain: journal with one chain. | test_two_programs_can_use_the_task_history_at_once, branch undo-brain: test_two_writers_keep_one_chain |
| A bad settings file | OpenUltron 302; pull requests 210<br>OpenJarvis 42, 103, 376, 401, 431, 458, 650, 651, 700, 735, 757, 763, 771, 1128, 1431, 1583; pull requests 679, 1404<br>NOCA 129, 186 | not present | src/openpa/config.py names the wrong setting and stops. | test_config_validation.py, test_config_errors.py, Rust a_corrupt_consent_file_asks_again_and_is_replaced |
| Memory or disk grows | OpenUltron pull requests 42<br>OpenJarvis 761, 764; pull requests 209<br>NOCA 164, 173, 200, 201, 203 | not present | Lists have fixed limits (server/session.py), logs are rotated (BrainLogs.swift), session logs are off unless asked for. A run of many hours was not measured. | BrainLogs tests in OpenPACoreTests |
| The brain never becomes ready | OpenUltron 82, 128, 135, 158<br>OpenJarvis 68, 200, 234, 253, 281, 288, 309, 331, 479, 531, 706, 1578; pull requests 51 | not present | app/Sources/OpenPACore/BrainLaunch.swift: a time limit, then the reason from the log. | BrainLaunchTests, BrainProcessTests, test_firstrun.py |
| Slow start or slow first answer | OpenUltron 102, 161, 326, 327; pull requests 297, 350<br>OpenJarvis 219, 227, 263, 559, 762, 766, 1073; pull requests 626<br>NOCA 101, 118, 119, 160 | not present | Connections are opened early and the voice models load on need. Not measured again here. | test_model_connections.py |
| A missing part is hidden | OpenUltron pull requests 74<br>OpenJarvis 81, 99, 225, 395, 502, 682, 688, 752, 774, 777, 780, 986, 1055, 1140, 1147, 1225, 1281, 1611; pull requests 149, 214, 636, 691, 1307 | not present | Doctor and the speech settings name the missing part. | test_a_missing_extra_is_explained, test_doctor_explains_missing_permissions_and_keys |
| Unclear error | OpenUltron 219, 222, 291, 293, 342, 379<br>OpenJarvis 868; pull requests 428, 1049, 1220<br>NOCA 103 | not present | src/openpa/providers/base.py next_step says what to do. | test_model_errors.py, test_routine_errors.py |
| Sleep, wake and clocks | OpenUltron pull requests 356, 363<br>OpenJarvis 776, 1363, 1436; pull requests 928, 1224, 1245<br>NOCA 84, 149, 189 | needs a real device | Capture waits for the screen to wake (ClientSession.swift). Real sleep and wake were not tried. Open PA has no schedules, so time zone bugs do not apply. | CaptureRestartTests |
| Silent or changed microphone | OpenUltron 77, 170<br>OpenJarvis 519, 1378 | needs a real device | app/Sources/OpenPAClient/Audio.swift handles a changed device. It does not say that a microphone is almost silent (gap OPA-oth-13). | MicStreamerStopTests, MicTapFormatTests, ListeningAudioWatchTests.swift |
| Speech heard wrongly | OpenUltron pull requests 58, 235<br>OpenJarvis 1564; pull requests 1094 | needs a real device | Errors are shown as errors, not as silence. Accuracy needs real speech. No list of names (gap OPA-oth-6). | test_a_503_is_a_transcription_failure_not_silence, test_silence_alone_never_starts_a_transcription |
| It hears itself | OpenUltron 227; pull requests 36, 110<br>OpenJarvis 734 | needs a real device | src/openpa/live/echo.py holds back what sounds like its own voice. | test_live_verdict_wait.py |
| Other languages | OpenUltron 298<br>OpenJarvis 1076; pull requests 296, 420, 1244, 1433 | needs a real device | Text files name their encoding and typed letters stay whole. Menus and questions are English only (gap OPA-oth-2). | test_text_files_name_their_encoding, test_a_combining_accent_stays_with_its_base |
| Letters lost while typing | OpenUltron pull requests 171<br>NOCA 79, 193 | needs a real device | clients/windows/src/keys.rs waits 15 ms per letter; OpenUltron pull request 171 found 5 ms too fast and 20 ms exact in Notepad on Windows 11. | test_type_chunks.py, Rust verify_typed_catches_silent_drops_without_leaking_text |
| Wrong place on a scaled or second screen | OpenUltron pull requests 103<br>NOCA 67 | needs a real device | Tested with made-up screens only. | MappingAndPlanTests, DisplayMoveTests, test_capture_display_contract.py |
| Old or heavy pictures | NOCA 71, 76, 77, 92; pull requests 57 | not present | Pictures are at most 1280 wide and an action on an old picture is checked again. | test_act_or_wait.py, test_a_confirmed_click_is_compared_with_the_newest_picture_however_recent |
| Opening, closing and scrolling apps | OpenUltron pull requests 47, 66, 69, 73, 288, 360<br>OpenJarvis pull requests 229<br>NOCA 159, 194 | needs a real device | Rules are tested; real apps were not. The Windows app cannot open apps yet (gap OPA-oth-4). | test_scrolling_that_changes_nothing_is_stuck, OpenTarget tests in OpenPACoreTests |
| Windows paths and letters | OpenUltron pull requests 115, 166<br>OpenJarvis 334, 373, 522, 660, 769, 789, 1059, 1166, 1246; pull requests 236, 638, 657, 684, 1120, 1248, 1273, 1449, 1450<br>NOCA 209 | needs a real device | Every text file names its encoding; Windows files with a byte mark load. No Windows PC was used. | test_text_files_name_their_encoding, test_utf8_config_from_windows_powershell, test_replay_bom.py |
| Permission asked or read wrongly | OpenUltron 377<br>OpenJarvis 1156; pull requests 1493<br>NOCA 83 | needs a real device | The microphone text and right are in app/Resources. NOCA 83 (macOS 27 Accessibility list) needs a real Mac. | test_permission_prompts_ask.py, test_firstrun.py |
| Updates break the app | OpenUltron 328<br>OpenJarvis 478, 712, 941, 1161; pull requests 52, 1350<br>NOCA 181 | needs a real device | Updates are off until our own signing key is ready. The signature, size and version checks are tested; a real update was not made. | test_update.py, UpdateInstallTests |
| Install fails | OpenUltron 93<br>OpenJarvis 64, 100, 122, 128, 191, 270, 271, 337, 350, 352, 372, 404, 430, 917, 967, 1060, 1135, 1264, 1275, 1291, 1552; pull requests 444, 445 | needs a real device | The Windows package was never installed on a real PC (OPA-win-3). | test_windows_msi_installer.py, BrainLaunchTests aDamagedBundledBrainAsksForAFreshDownload |
| Windows blocks an unsigned file | OpenUltron 46, 59, 95<br>OpenJarvis 1184, 1278, 1543, 1551, 1595<br>NOCA 124 | present | clients/windows/README.md says the files are unsigned, so Windows can warn or block them. Not fixed: signing needs a certificate (gap OPA-oth-5). | none |
| Looks of their own windows | OpenUltron pull requests 86<br>OpenJarvis 261, 733, 864, 1397; pull requests 646, 648, 1380 | not applicable | About their screens, not ours. | none |
| Their own test setup | OpenJarvis 787, 1092 | not applicable | About their tests. | none |
| Their guides | OpenJarvis 1566 | not applicable | About their text. | none |
| Question | OpenJarvis 1330 | not applicable | No failure described. | none |
| Single failures | OpenUltron 311, 367; pull requests 218, 247<br>OpenJarvis 164, 540, 722, 1115; pull requests 673, 1017, 1284<br>NOCA 206 | mixed | OpenUltron 311 (start at login) needs a real device. OpenJarvis 164, 540 and 722 (the assistant gives a wrong name or repeats examples as facts) depend on the model and were not checked. The rest are about parts Open PA does not have. | none |
| Wishes | OpenJarvis 104, 132, 274, 1301, 1302, 1454, 1530 | not applicable | Not failures. The ones that fit Open PA are in the gap list below. | none |

## Features they have or their users want

Logged in Plane as gaps OPA-oth-1 to OPA-oth-15: a system notification when a task ends, other languages, voice on Windows, opening apps on Windows, signed Windows files, a list of names for speech, an optional check of the owner's voice, apps never to touch, news of a new version, cost on the receipt, reminders, saving a receipt, a quiet microphone warning, going on with a cut-off task, and reuse of the fixed prompt.

## What we did not check

- Most issue texts were read up to their first 1,100 to 1,500 characters and last two comments.
- Pull requests were judged by title and description. Only OpenUltron 84, 99 and 148 were read as code.
- No Windows PC, no real microphone, no second screen, no sleep and wake, no real install or update.
- Whether the voices read formatting signs aloud, two copies of the Mac app at once, and memory use over many hours.

The full list, one entry for each issue, is in `other-projects-bugs.json`.
