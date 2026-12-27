# Upstream bugs: Freefall

Date: 2026-12-27

Open PA started from Freefall. All 754 Freefall issues were checked against our code. A verdict comes from our code and tests, never from the state of the issue.

## Totals

| | Count |
|---|---|
| Bugs | 489 |
| Features | 149 |
| Questions | 37 |
| Other platforms (Linux, phone) | 39 |
| Duplicates | 16 |
| Empty or spam | 24 |

Of the 500 bugs and duplicates with a verdict:

| Verdict | Count |
|---|---|
| Present when we started | 290 |
| - fixed, with a test | 159 |
| - partly fixed | 1 |
| - changed, but not confirmed on a real device | 2 |
| - still open | 128 |
| Not present | 169 |
| Cannot tell without a real device | 31 |
| Not applicable | 10 |

How sure we are:

- Fixed bugs: a test failed before the fix and passes after it. Three small ones have no test of their own (freefall 1789, 3165, 3303).
- Open bugs were found by reading the code. Most have no failing test yet, so some may turn out not to be real. The two with a strict xfail test (freefall 2048 and 3417) are confirmed: Open PA asks once more than needed, which is the safe side.
- Freefall 3405 points to a security advisory that is not public, so it cannot be checked.
- File lines and full reasons for all 754 issues are in [upstream-bugs-freefall.json](upstream-bugs-freefall.json).

## Fixed

| Issue | Bug | Status | Commit | Test |
|---|---|---|---|---|
| freefall 747 | Windows Background element actions can still steal the foreground | changed, not confirmed on a device | 997ea63 | type-checked only |
| freefall 865 | open "App"wait 1000 is taken as one app name | fixed | 0e6988a | tests/test_upstream_providers_and_voice.py::test_a_line_glued_to_an_app_name_is_refused |
| freefall 1052 | A second command on the same line is silently dropped | fixed | 0e6988a | tests/test_lines_parity_fixture.py::test_every_line_parses_the_same; tests/test_upstream_session_and_stream.py::test_words_after_a_finished_command_are_refused |
| freefall 1092 | Instant type keeps single curly quotes | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_curly_quotes_around_instant_text_are_not_typed |
| freefall 1167 | App crashes when Date >= is missing on macOS 27.2 | changed, not confirmed on a device | 22cf0fd | Swift suite only |
| freefall 1637 | Failed turn reports zero commands | fixed | fbb0447 | tests/test_upstream_small_faults.py::test_a_failed_turn_counts_the_commands_that_ran |
| freefall 1727 | claude: instead of anthropic: loses the configured model | fixed | d83dd2f | tests/test_upstream_small_faults.py::test_claude_and_google_are_the_same_services_as_their_other_names |
| freefall 1731 | After a busy reply the wrong recording is sent | fixed | 01da4dc | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::theFallbackNeverUsesAnotherRecording |
| freefall 1734 | Gemini Live skips its fallback for models/ names | fixed | 4fe3baf | tests/test_upstream_small_faults.py::test_gemini_live_keeps_its_fallback_for_a_models_name |
| freefall 1758 | Odd values silently turn confirmations off | fixed | a259339 | tests/test_upstream_settings_and_replies.py::test_a_misspelled_true_or_false_is_an_error |
| freefall 1760 | Task database is readable by other users of the computer | fixed | 0e6988a | tests/test_upstream_session_and_stream.py::test_the_task_database_is_for_its_owner_only |
| freefall 1763 | Extra words on a command line are dropped or misread | fixed | 0e6988a | tests/test_upstream_session_and_stream.py::test_words_after_a_finished_command_are_refused |
| freefall 1778 | Windows consent text misses two services | fixed | 97d0d04 | clients/core/src/disclosure.rs::a_server_the_brain_places_elsewhere_is_named |
| freefall 1789 | An unreadable reply can be retried twice | fixed | 56aad03 | one retry per turn; no own test |
| freefall 1791 | Failed recording destroys the WAV file it replaces | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_a_bad_rate_does_not_destroy_the_recording |
| freefall 1796 | Release after stop forgets keys it could not let go | fixed | fbb0447 | tests/test_upstream_stop_and_failures.py::test_a_key_that_could_not_be_released_is_kept_and_tried_again |
| freefall 1797 | Windows Defender safety gate misses quoted service names, sc server targets, and service display names | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 1799 | Gemini Interactions Live drops tool arguments and reconnect requests | fixed | 4fe3baf | tests/test_upstream_targets_and_input.py::test_a_live_tool_call_keeps_its_arguments_as_text |
| freefall 1806 | First launch can pick a text-only gemma3 size | fixed | 25de78f | tests/test_upstream_small_faults.py::test_a_text_only_gemma_is_not_picked |
| freefall 1808 | replay prints a blank error although the log has one | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_replay_shows_the_error_of_a_failed_run |
| freefall 1812 | Voice request finishing after a stop still starts a task | fixed | 22cf0fd | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::textHeardAfterAStopIsDropped |
| freefall 2034 | A shortened element list is not sent again when complete | fixed | 01da4dc | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::aTableIsSentAgainWhenItBecomesComplete |
| freefall 2049 | TLS connection errors are not retried | fixed | 09075a2 | tests/test_upstream_providers_and_voice.py::test_a_dropped_tls_stream_is_retried_and_a_bad_certificate_is_not |
| freefall 2161 | Mac app does not know some right-side key names | fixed | 01da4dc | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::theRightSideNamesOfTheBrainAreKnown |
| freefall 2178 | Moving the mouse in dry run cancels planned typing | fixed | 665835a | clients/core/tests/session_fake.rs::the_user_never_interrupts_a_dry_run |
| freefall 2252 | Fast path: a camelCase element name hides both the risk words and the sensitive field words | fixed | 39e0382 | tests/test_camelcase_names.py::test_a_camelcase_secret_name_is_sensitive |
| freefall 2268 | A task mode given over MCP stays for later tasks | fixed | e9a66f0 | tests/test_upstream_session_and_stream.py::test_a_task_mode_ends_with_its_task |
| freefall 2274 | Client can answer for an app other than the shared one | fixed | 22cf0fd | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::aQueryNeverPicksTheApp |
| freefall 2286 | Remote self-hosted model is shown as staying on this computer | fixed | 97d0d04 | clients/core/src/disclosure.rs::every_gemini_service_is_google |
| freefall 2301 | A carriage return in a planner line rewrites the confirmation prompt the user reads | fixed | 39e0382 | tests/test_line_break_sinks.py::test_risk_prompt_escapes_the_action_line_but_keeps_context_lines |
| freefall 2334 | Some files are read without UTF-8 on Windows | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_every_text_file_is_read_as_utf8 |
| freefall 2406 | Fractional task id closes a real task; huge id crashes | fixed | e9a66f0 | tests/test_upstream_targets_and_input.py::test_an_odd_task_id_never_changes_a_task |
| freefall 2527 | Gemini retry keeps the small output limit | fixed | d83dd2f | tests/test_upstream_small_faults.py::test_gemini_gives_the_retry_room_to_think |
| freefall 2630 | Listing tasks over MCP cancels a running local dry run | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_listing_tasks_does_not_end_a_running_local_dry_run |
| freefall 2684 | Safety gate does not recognise a non-English Chromium address bar: every Return asks, task stops as "command ... | fixed | ea1e0b1 | tests/test_upstream_gate_rest.py::test_chromes_address_bar_is_known_in_other_languages |
| freefall 2704 | macOS: Device Hub returns pid=-1, private capture fails and background clicks report false success | fixed | 01da4dc | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::anAppWithoutAProcessIsNeverATarget |
| freefall 2712 | Local model server not running shows "Check your connection or proxy" | fixed | 09075a2 | tests/test_upstream_providers_and_voice.py::test_a_local_server_that_is_off_is_not_called_a_network_fault |
| freefall 2715 | A copy line is refused as stale_target, which drops the turn's done | fixed | e9a66f0 | tests/test_upstream_small_faults.py::test_a_copy_is_cut_from_its_own_picture_and_is_never_stale |
| freefall 2717 | erase X Y W H never frees kept-drawing slots, so new kept drawings are refused | fixed | 25de78f | tests/test_upstream_small_faults.py::test_erasing_an_area_frees_kept_places |
| freefall 2738 | Safety gate: a destructive command that is not a delete is not on the deny list | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 2823 | Live mode incorrectly treats scroll coordinates as valid click targets | fixed | 22a83fd | tests/test_upstream_settings_and_replies.py::test_only_one_plain_click_locates_a_target |
| freefall 2921 | Windows client returns no_frame_mapping on mouse and keyboard actions | fixed | 997ea63 | clients/core/tests/session_fake.rs::a_click_on_a_frame_from_minutes_ago_still_has_its_mapping |
| freefall 2968 | An unquoted answer that starts with a number is refused ("answer 3 emails are unread") | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_an_answer_without_quotes_keeps_its_words |
| freefall 3026 | Live mode: "scroll down" scrolls the browser tab instead of the page, then reports success | fixed | 4fe3baf | tests/test_upstream_targets_and_input.py::test_windows_role_names_count_as_roles |
| freefall 3046 | Replay loses run_done.status after the planner types the word “done” | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_the_run_record_keeps_its_result_after_done_was_typed |
| freefall 3047 | CLI counts “keep going if one fails” as a 21st task and rejects a 20-task | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_keep_going_is_not_counted_as_a_task |
| freefall 3074 | redact() leaves GitHub, AWS, Google OAuth and other credential shapes in plain text | fixed | ea70322 | tests/test_redact.py |
| freefall 3081 | Push to talk queues 停停停 or やめてやめて as a new task instead of stopping the | fixed | 0e6988a | tests/test_upstream_session_and_stream.py::test_repeated_and_other_width_stops_are_stops |
| freefall 3082 | Stop or disconnect can leave early speech recognition running just after push-to-talk release | fixed | e9a66f0 | tests/test_upstream_stop_and_failures.py::test_cancelling_early_speech_hands_back_the_run_to_wait_for; tests/test_upstream_stop_and_failures.py::test_stop_waits_until_early_speech_has_ended |
| freefall 3083 | Gate hard deny lets dd through when if= or of= comes after other flags | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3084 | Gate hard deny misses PowerShell Stop-Process aliases spps and kill | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3085 | Gate hard deny misses mke2fs, wipefs, mkswap, blkdiscard and diskutil erase variants | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3086 | Gate misses find -delete in the hard-deny rules | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3087 | Gate lets PowerShell dynamic invocation of Remove-Item through | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3088 | Gate lets empty $@ and $* hide hard-deny commands | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3089 | Gate misses piped interpreters that read stdin through a redirection | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3090 | Gate misses eval of a base64-decoded command substitution | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3091 | Gate misses PowerShell .NET File and Directory delete APIs | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3092 | Gate misses PowerShell commands after double-dash switches | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3093 | Gate misses quoted Windows executable paths with spaces | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3094 | Gate misses cmd commands after for and if control flow | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3097 | Gate misses robocopy mirror and purge deletes | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3098 | Gate misses PowerShell Remove-ItemProperty registry deletes | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3099 | Gate lets PowerShell assignment before Remove-Item through | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3100 | Windows Drive-mode delete key acts as Backspace and del is unsupported | fixed | 997ea63 | clients/windows/src/keys.rs::delete_is_the_delete_key_and_backspace_is_not |
| freefall 3101 | Gate misses Windows service stop commands | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3102 | Gate misses destructive wmic call verbs | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3103 | Gate misses PowerShell Clear-Content and Set-Content cmdlets | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3104 | Gate misses takeown ownership changes | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3105 | Gate misses icacls permission changes | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3106 | Windows: models stops listing rows when a redirected stream cannot encode an ID | fixed | c41ee1e | tests/test_upstream_targets_and_input.py::test_models_prints_every_row_on_a_narrow_code_page |
| freefall 3116 | macOS Settings shows an empty Memory list after a user task is remembered | fixed | 22cf0fd | app/Tests/OpenPAAppTests/TalkSessionTests.swift::rememberingATaskTellsTheOpenSettings |
| freefall 3122 | doctor: a `#`, `?` or `%` in the data folder path breaks the task store | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_a_data_folder_with_url_characters_is_readable |
| freefall 3123 | open: a file name ending in .zip or .mov opens as a website | fixed | 22a83fd | tests/test_upstream_settings_and_replies.py::test_a_file_name_is_not_opened_as_a_site |
| freefall 3128 | Updater crashes when an ed25519 key is not a string | fixed | c41ee1e | tests/test_upstream_targets_and_input.py::test_an_update_key_that_is_not_text_is_a_message |
| freefall 3129 | Gemini Computer Use scrolls the document center when target coordinates are missing or invalid | fixed | 5008a96 | tests/test_upstream_settings_and_replies.py::test_gemini_scroll_without_a_point_runs_nothing |
| freefall 3132 | Windows: a SOCKS proxy in system settings crashes `freefall doctor` and fails hosted model calls | partly fixed | 09075a2 | tests/test_upstream_providers_and_voice.py::test_a_proxy_httpx_cannot_use_is_named_not_a_crash; tests/test_upstream_providers_and_voice.py::test_doctor_survives_a_proxy_it_cannot_use |
| freefall 3134 | OpenAI Responses: a server that splits one JSON event across multiple `data:` lines breaks the | fixed | d83dd2f | tests/test_upstream_targets_and_input.py::test_an_event_split_over_several_data_lines_is_read |
| freefall 3138 | Routines: a name matches its equivalent Unicode spellings | fixed | e9a66f0 | tests/test_upstream_small_faults.py::test_a_routine_is_found_in_either_unicode_spelling |
| freefall 3146 | Instant: a literal plus collapses in press chords (`press cmd++` plans plain `cmd`) | fixed | 22a83fd | tests/test_upstream_settings_and_replies.py::test_press_cmd_plus_plus_keeps_the_plus |
| freefall 3147 | Live draw: a busy batch is reported as drawn and drawn error text as failed | fixed | 4fe3baf | tests/test_upstream_small_faults.py::test_a_busy_drawing_is_reported_as_failed_and_error_text_is_not |
| freefall 3148 | Draw: link-only answer/card text serializes without its text and stops round-tripping | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_an_answer_that_is_only_a_link_is_refused |
| freefall 3149 | Live: a CJK element name falls back to a role-only match and presses the wrong | fixed | 22a83fd | tests/test_upstream_settings_and_replies.py::test_a_name_in_another_script_is_matched_by_name |
| freefall 3150 | Capture: --exclude-app is silently ignored on the mss backend and on the auto fallback | fixed | 0e6988a | tests/test_upstream_session_and_stream.py::test_exclude_app_is_never_dropped |
| freefall 3152 | Privacy: the masked rect pad blanks one extra pixel column and row | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_only_the_covered_pixels_are_left_out |
| freefall 3153 | Decide: decomposed imperative words score below the accept threshold | fixed | ea1e0b1 | tests/test_upstream_small_faults.py::test_request_words_are_found_in_either_unicode_spelling |
| freefall 3155 | Audio: halfwidth katakana, fullwidth Latin and bidi marks break stop-word matching | fixed | 0e6988a | tests/test_upstream_session_and_stream.py::test_repeated_and_other_width_stops_are_stops |
| freefall 3156 | Open: an explicit port makes example.app:8443 a refused scheme | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_a_port_makes_a_name_an_address |
| freefall 3157 | Capture: an explicitly empty display snapshot is re-enumerated instead of honored | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_no_displays_means_none |
| freefall 3159 | Live: "this" is stemmed before the stop filter and prefix-matches wrong titles | fixed | 22a83fd | tests/test_upstream_settings_and_replies.py::test_this_is_not_part_of_a_name |
| freefall 3160 | VAD: flush leaves onset tracking, pre-roll and the peak running into the next utterance | fixed | 0e6988a | tests/test_upstream_targets_and_input.py::test_flush_ends_the_utterance_completely |
| freefall 3162 | Local speech-to-text: a query on the base URL lands the endpoint inside the query string | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_a_local_speech_address_drops_its_query |
| freefall 3165 | bench live raises SameFileError after writing results when --json names the default report | fixed | 4fe3baf | no own test |
| freefall 3168 | TaskStore.note_for: failed SQLite commit leaks into the next write and poisons _raw_notes on reused rowid | fixed | 0e6988a | tests/test_upstream_targets_and_input.py::test_a_note_that_was_not_committed_is_not_saved_by_the_next_write |
| freefall 3169 | Session.queue_next mutates self.list and spawns run_list before checking MAX_ITEMS and mode | fixed | e9a66f0 | tests/test_upstream_stop_and_failures.py::test_a_refused_follow_up_leaves_the_running_task_alone |
| freefall 3170 | OpenAICompatibleProvider.stream raises TypeError instead of ProviderError when error.message is null or ... | fixed | d83dd2f | tests/test_upstream_stop_and_failures.py::test_an_error_without_a_text_message_is_a_provider_error |
| freefall 3171 | Delayed accessibility tables roll back numbered controls in ordered client sessions | fixed | 0e6988a | tests/test_upstream_session_and_stream.py::test_a_late_element_table_does_not_replace_a_newer_one |
| freefall 3174 | SessionBrain.refuses_long_type bypasses _count_refusal(), letting refused Windows Drive batches exceed ... | fixed | e9a66f0 | tests/test_upstream_stop_and_failures.py::test_refused_long_text_counts_every_turn |
| freefall 3175 | LiveAgent._frames: uncaught send_frame error during idle keepalive kills frame pump without stopping Live | fixed | 4fe3baf | tests/test_upstream_stop_and_failures.py::test_a_failed_keepalive_frame_ends_live_with_a_reason |
| freefall 3176 | Gemini Computer Use: string "false" for clear_before_typing or press_enter clears text and presses Return | fixed | 5008a96 | tests/test_upstream_settings_and_replies.py::test_gemini_text_flag_that_is_not_a_bool_runs_nothing |
| freefall 3205 | safety/gate: shell denylist bypassed by empty $()/``, nested parens in $(...), and split rm flags | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3206 | safety/gate: Windows denylist bypassed by for ... do and if ... without start | fixed | 39e0382 | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3207 | safety/gate: single-character press keys bypass SafetyGate.track_line and line_check | fixed | 39e0382 | tests/test_gate_typed_line.py::test_single_key_press_does_not_bypass_typed_line_deny |
| freefall 3208 | safety/gate: _FREE_TEXT placeholder masks other NAME_KEYS and single-word blind type skips lands_blind | fixed | 39e0382 | tests/test_gate_always_ask.py::test_free_text_placeholder_does_not_mask_password_title_or_blind_type |
| freefall 3217 | Windows and Linux clients exit successfully after the first item in a multi-task --text request | fixed | 997ea63 | clients/core/src/runner.rs::a_task_list_is_waited_for_to_its_end |
| freefall 3218 | A stereo WAV with opposite polarities cancels a spoken request before transcription | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_opposite_channels_do_not_cancel_the_voice |
| freefall 3229 | Windows and Linux can time out waiting for session.created while the brain imports task modules | fixed | e9a66f0 | tests/test_upstream_targets_and_input.py::test_the_windows_greeting_does_not_load_the_planner |
| freefall 3238 | Background: `type` or `press` after opening a link can go to the app in front | fixed | 22cf0fd | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::keysAfterABackgroundLinkWaitForItsBrowser |
| freefall 3249 | One local model that fails to start hides a working push-to-talk fallback | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_the_next_speech_model_is_tried_when_the_first_cannot_start |
| freefall 3254 | Safety gate: the credential name floor misses passwd and every pass + separator spelling | fixed | 39e0382 | tests/test_gate_always_ask.py::test_every_spelling_of_a_password_field_asks |
| freefall 3259 | ChatGPT plan: Stop can cancel locally without interrupting a turn that has just started | fixed | d83dd2f | tests/test_upstream_stop_and_failures.py::test_stop_before_codex_names_the_turn_still_stops_codex |
| freefall 3267 | A cached OpenRouter or Vercel model list is shown for a different configured server | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_each_custom_server_has_its_own_model_list |
| freefall 3268 | `freefall notes` crashes with a traceback when the note cannot be saved | fixed | c41ee1e | tests/test_upstream_stop_and_failures.py::test_a_note_that_cannot_be_saved_is_a_message |
| freefall 3269 | Live stays on when its event stream fails without a `closed` event | fixed | 4fe3baf | tests/test_upstream_stop_and_failures.py::test_live_ends_when_its_event_stream_ends |
| freefall 3274 | A rejected task list can still send its first item to the planner and change | fixed | 0e6988a | tests/test_upstream_targets_and_input.py::test_a_rejected_list_leaves_no_task_behind |
| freefall 3275 | DeepSeek chat accepts a /v1 base URL but push to talk adds /v1 twice | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_deepseek_speech_has_one_v1 |
| freefall 3282 | Stop queued during local Whisper conversion runs after the HTTP handoff | fixed | 0e6988a | tests/test_upstream_targets_and_input.py::test_local_whisper_prepares_the_sound_outside_the_event_loop |
| freefall 3284 | Windows client + Live: ax.query roles are "button"/"field"/…, but match_ax only scores ... | fixed | 4fe3baf | tests/test_upstream_targets_and_input.py::test_windows_role_names_count_as_roles |
| freefall 3286 | Live and WebSocket lanes fail on Windows socks:// system proxies and silently bypass ALL_PROXY | fixed | 09075a2 | tests/test_upstream_providers_and_voice.py::test_live_reads_a_socks_proxy_from_the_system |
| freefall 3297 | Trailing consecutive wait lines end early and fail notes-011-busy-note in the 100-case e2e suite | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_waits_at_the_end_of_a_turn_run_in_full |
| freefall 3301 | Gemini Computer Use inserts a blank line when CRLF straddles the type command limit | fixed | 5008a96 | tests/test_upstream_settings_and_replies.py::test_gemini_long_text_does_not_gain_a_blank_line |
| freefall 3303 | Guide can attach the same inspected area twice after an A, B, A sequence | fixed | fbb0447 | no own test |
| freefall 3305 | A running brain keeps using an on-device speech model after repair or removal | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_a_repaired_speech_model_is_loaded_again |
| freefall 3313 | Voice: Burmese language code `my` produces ambiguous planner and STT prompts | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_a_language_without_a_name_is_said_to_be_a_language |
| freefall 3326 | Empty MCP calls can request a local screen backend before reporting an input error | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_a_bad_mcp_call_never_reaches_the_screen |
| freefall 3363 | The Rust parser accepts array payloads for known protocol events that require object data | fixed | 97d0d04 | clients/protocol/src/lib.rs::event_data_is_an_object |
| freefall 3365 | Drive: "open Safari" can repeat until the user stops it | fixed | fbb0447 | tests/test_upstream_targets_and_input.py::test_drive_says_once_that_the_app_is_open |
| freefall 3366 | Drive: a web page asked for in Safari opens in the default browser | fixed | 22cf0fd | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::aPageOpensInTheBrowserTheTaskJustOpened |
| freefall 3368 | WireSink.execute raises TypeError when a client sends a non-hashable observed.open value | fixed | e9a66f0 | tests/test_upstream_stop_and_failures.py::test_an_odd_open_reply_does_not_end_the_task |
| freefall 3369 | DexterPointer click pacing ignores cfg.button_threshold and uses >= instead of > in presses_twice | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_dexter_uses_the_same_limit_for_one_and_two_clicks |
| freefall 3370 | LiveAgent: cancelled tool calls grow _answered unboundedly instead of sharing the 64-entry replay cap | fixed | 4fe3baf | tests/test_upstream_small_faults.py::test_cancelled_live_calls_are_remembered_up_to_the_same_limit |
| freefall 3371 | app_status._age clamps future-dated checked_at timestamps to 0 and reports "just now" | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_a_permission_check_from_the_future_is_not_just_now |
| freefall 3378 | macOS can overwrite an unreadable or newer memory.json after startup | fixed | 22cf0fd | app/Tests/OpenPACoreTests/MemoryKeptTests.swift |
| freefall 3379 | macOS frame changes can exclude the sampled pixel on small crops | fixed | 22cf0fd | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::aChangedAreaHoldsThePixelThatWasRead |
| freefall 3393 | Windows: the Python backend (act/windows.py) scrolls 40 wheel units per line, three times too far | fixed | c41ee1e | tests/test_upstream_targets_and_input.py::test_a_windows_scroll_line_is_a_third_of_a_notch |
| freefall 3395 | Windows: clicks go to the wrong button when the primary mouse button is set to | fixed | 997ea63 | clients/windows/src/keys.rs::a_swapped_mouse_gets_the_other_physical_button; tests/test_upstream_targets_and_input.py::test_windows_clicks_follow_a_swapped_mouse |
| freefall 3396 | Live clicks a different control from the one you named | fixed | 4fe3baf | tests/test_upstream_targets_and_input.py::test_the_controls_own_name_beats_text_that_only_mentions_it |
| freefall 3397 | Drive: after a click is refused as stale, the next key press is refused too | fixed | 56aad03 | tests/test_upstream_keys_after_stale.py::test_the_app_in_front_is_asked_for_after_a_stale_refusal |
| freefall 3402 | vercel: a tool call whose index is null or a non-numeric string discards the whole | fixed | d83dd2f | tests/test_upstream_stop_and_failures.py::test_a_tool_call_without_a_usable_index_keeps_the_others |
| freefall 3404 | tasks: the notes index is created only on the in-memory store, so every publish scans | fixed | 0e6988a | tests/test_upstream_small_faults.py::test_notes_are_read_by_task_through_an_index |
| freefall 3406 | doctor: a multi-line field in readiness.json adds rows to the permissions table, so it can | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_a_status_field_cannot_add_rows |
| freefall 3407 | client.state: the brain keeps keys its own schema forbids, and serialises them into the planner | fixed | e9a66f0 | tests/test_upstream_stop_and_failures.py::test_the_brain_keeps_only_declared_client_state |
| freefall 3418 | Drive scrolls less than asked: the distance is not scaled from the frame to the | fixed | 01da4dc | app/Tests/OpenPAClientTests/InstantClientTests.swift::instantLinesParseOnTheClient; app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::scrollDistanceFollowsTheDisplay |
| freefall 3420 | OpenAI and ChatGPT planners: a reply with two messages loses its first command, and the | fixed | d83dd2f | tests/test_upstream_session_and_stream.py::test_the_first_command_of_a_second_message_is_not_lost |
| freefall 3422 | gemini: default_thinking() misses gemini-helium and build_payload() sends deprecated temperature on newer ... | fixed | 09075a2 | tests/test_upstream_providers_and_voice.py::test_named_gemini_4_models_get_their_lowest_thinking; tests/test_upstream_providers_and_voice.py::test_temperature_is_left_out_where_gemini_dropped_it |
| freefall 3423 | Instant scroll treats an explicit line count as a notch count | fixed | c41ee1e | tests/test_upstream_targets_and_input.py::test_live_scroll_aimed_at_a_tab_moves_the_page_instead; tests/test_upstream_targets_and_input.py::test_a_number_of_lines_scrolls_lines |
| freefall 3424 | A long typed task that says "this" is told the user means the button under | fixed | e9a66f0 | tests/test_upstream_targets_and_input.py::test_a_long_typed_task_is_not_tied_to_the_control_under_the_pointer |
| freefall 3425 | Notes for ΦΩΣ disappear when the app is identified as ΦΩΣ.app | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_notes_for_a_greek_app_are_found_by_its_file_name |
| freefall 3426 | load_config accepts invalid values inside the key_envs table | fixed | a259339 | tests/test_upstream_settings_and_replies.py::test_key_envs_must_be_lists_of_names |
| freefall 3428 | bug(config): risk_threshold outside 0 to 1 is accepted instead of rejected at load time | fixed | a259339 | tests/test_upstream_settings_and_replies.py::test_a_risk_threshold_that_can_never_ask_is_an_error |
| freefall 3429 | Every unfinished task's full text, pasted resume included, is sent again in every prompt | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_unfinished_tasks_are_one_short_line_in_the_prompt |
| freefall 3430 | macOS: cancelling a speech model download right after it starts crashes Freefall (task not launched) | fixed | 22cf0fd | app/Tests/OpenPAAppTests/SpeechModelsTests.swift::cancelBeforeTheToolRunsDoesNotCrash |
| freefall 3436 | macOS: push to talk while connecting starts the mic twice, and a recording can outlive | fixed | 22cf0fd | app/Tests/OpenPAAppTests/TalkSessionTests.swift::talkWhileConnectingWaitsInsteadOfRecording |
| freefall 3439 | Push-to-talk: a request cut off after "Open" starts the planner instead of asking what to | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_a_request_cut_after_open_asks_what_to_open |
| freefall 3440 | session.created reports freefall/0.2 instead of the installed version | fixed | e9a66f0 | tests/test_upstream_small_faults.py::test_the_greeting_names_the_real_version |
| freefall 3444 | macOS: the menu bar freezes for about 2 s per state report while a Background | fixed | 22cf0fd | app/Tests/OpenPAClientTests/UpstreamFaultsTests.swift::aStateReportNeverWaitsForALaunch |
| freefall 3446 | Account status reads can buffer far more than the 64 KiB output limit | fixed | f835338 | tests/test_upstream_providers_and_voice.py::test_a_sign_in_check_keeps_only_the_first_part_of_its_output |
| freefall 3447 | Instant command parsing can select the wrong action for a dotless i | fixed | c41ee1e | tests/test_upstream_targets_and_input.py::test_live_scroll_aimed_at_a_tab_moves_the_page_instead |
| freefall 3448 | Catalog treats object keys as model capabilities even when their values are false | fixed | c41ee1e | tests/test_upstream_small_faults.py::test_a_capability_that_is_an_object_is_not_a_capability |
| freefall 3449 | An apostrophe in an unquoted answer causes an unterminated string error | fixed | 0e6988a | tests/test_lines_parity_fixture.py::test_code_point_sweeps_are_unchanged; tests/test_upstream_small_faults.py::test_an_answer_without_quotes_keeps_its_words |
| freefall 3450 | Retry-After sent as an HTTP date is ignored, so the one model retry can fire | fixed | d83dd2f | tests/test_upstream_small_faults.py::test_retry_after_can_be_a_date |
| freefall 3451 | notes add and notes remove delete every app and note past the caps from the | fixed | 22a83fd | tests/test_upstream_settings_and_replies.py::test_adding_or_removing_a_note_keeps_notes_past_the_limits |

Ten more faults had no issue, only an open pull request. They are fixed too: downloaded programs run through other shells, `cipher /w:C:`, starting a second agent through other launchers, a checker route that passed the allowlist, a key sent to the wrong local server, half a line run when a stream ends, a held key left down after a refused line, risk words next to Chinese or Japanese text, reply and trash words in Spanish and Chinese, and the offline demo that never finished on a new Mac.

## Still open

| Issue | Bug | Why | Test |
|---|---|---|---|
| freefall 214 | Background type reports ok though no text arrived | When the Accessibility insert cannot be confirmed, keys are posted to the process and the step returns ok with via pid-events; nothing reads the field back. ... | none |
| freefall 797 | MSI build fails when paths contain spaces | Two unquoted path remaps are joined into RUSTFLAGS, which cargo splits on spaces. The existing test never uses a path with a space. | none |
| freefall 928 | Stop after a refused line does not say which or why | All three stops here use the fixed text command failed or denied; only a refused second send sets stop_reason. Existing tests assert the bare text. | none |
| freefall 980 | Requests keep a dead proxy after proxy settings change | The pooled client is cached per address and event loop and reads the proxy once. Probe: after changing https_proxy the same client is returned. A brain restart ... | none |
| freefall 1017 | Hands-free Mandarin request splits before its negation | The end-of-speech silence is a fixed 500 ms for every language. Probe with a 540 ms quiet gap produced two utterances, so a late do-not can arrive after the ... | none |
| freefall 1051 | Planner loops when the opened window cannot be seen | The repeat guards now stop the loop, but on the Mac nothing tells the planner or the user that the window is covered or on another display; only the Windows ... | none |
| freefall 1061 | Windows launcher: trailing backslash or quote-only input breaks the task | Quotes are removed but a final backslash still escapes the closing quote of --text, and a quote-only or blank line is passed on empty. cmd.exe not available ... | none |
| freefall 1090 | Leak scan slows quadratically on long lines | The email pattern rescans every start position. Probe: 10k characters 0.16 s, 20k 0.64 s, 40k 2.5 s. | none |
| freefall 1260 | Windows CLI asks to confirm every type and Enter | Key codes and mangled typing are fixed. The third point stays: on Windows the CLI passes no element reader, so the focused element is unknown and every type ... | none |
| freefall 1292 | Windows launcher splits tasks over 1023 characters | The task is read with set /p, which cmd.exe limits to 1023 characters; the rest becomes the next task. Dry-run only from this launcher. cmd.exe not available ... | none |
| freefall 1297 | System Settings sidebar click in Background does nothing, reports ok | Sidebar rows have no press action and no code selects a row, so the click falls through to posted events and returns ok unchecked; web apps are refused but ... | none |
| freefall 1611 | Live benchmark sends audio at the wrong time | Each audio chunk is sent at the start of its interval and the short last packet still waits a full 40 ms, so measured speech end is off. | none |
| freefall 1612 | Log says on-device voice even after cloud audio played | The failure path always logs "using the on-device voice", also when part of the cloud audio already played and nothing is spoken again. | none |
| freefall 1626 | Windows MSI bundles the last 3.13 Python with binaries | build-msi.ps1 pins Python 3.13.17; python.org ships no later 3.13 Windows zip, so later security fixes cannot be picked up. | none |
| freefall 1634 | OpenAI Live asks for a reply while one is running | send_text and send_tool_result send response.create without tracking an active response, which the API refuses. | none |
| freefall 1663 | Page Up that moves nothing is not reported to the model | Still screens are counted only for pointer lines (STILL_VERBS), so a paging key with no effect gives the model no "nothing changed" note and it may repeat it ... | none |
| freefall 1673 | mypy errors in the source keep types report-only | pyproject still runs mypy report-only and the listed errors come from the same commit line; mypy is not installed here so the count was not measured. | none |
| freefall 1733 | Windows frame gets a capture time later than its picture | captured = now() is taken before grabbing a WGC frame that may have been buffered long before, so an old picture can pass as newer than an action. | none |
| freefall 1768 | Curly quotes inside typed text become straight quotes | A fix was tried and taken back: PowerShell reads curly quotes as quotes, so keeping them hid shell text from the safety gate. | tests/test_lines_parity_fixture.py (shows why) |
| freefall 1804 | Long confirmation text makes the pill wider than the screen | The summary is one line with fixedSize and no width limit; PillPlacement keeps the right edge in view, so Cancel and Now show but the start of the text is cut ... | none |
| freefall 1826 | Launcher hides that Smart App Control blocked the client | client_failed prints one general message for every exit code. | none |
| freefall 1838 | Doctor misses a slow local model server | The check gives a local server 0.5 s, and localhost may try IPv6 first. | none |
| freefall 1889 | Dry run history says Clicked | Steps use the past tense for actions that were only planned. | none |
| freefall 1955 | Blocking file and process calls inside async code | The Windows control file is written on the event loop and the Live benchmark calls subprocess.run and opens logs there. | none |
| freefall 1981 | Refused run says nothing ran although earlier steps did | The "every line was refused" result says nothing ran even when earlier turns acted, and wait or say does not reset the count. | none |
| freefall 1996 | Four Swift compiler warnings, one hides a missing check | Draw.swift:343 still has "where n == 4" on the last pattern only, so box, highlight and ellipse are accepted with any number of values; DrawLayer.swift:211 ... | none |
| freefall 2000 | CLI voice exits leave the log and task store open | The early returns of run come before the finally that closes telemetry and the task store. | none |
| freefall 2033 | Early completion throws away an answer already written | When step_done says done, the held next turn is cancelled whole, so an answer or a question already parsed in it is lost and the task says completed. | none |
| freefall 2047 | Written Guide answers are never spoken | Only say lines go to the voice; an answer line is shown but silent with Speak replies on. | none |
| freefall 2048 | Return after `type` always asks for confirmation, even in Chrome's address bar | Asks once more than needed. The safe side, so not loosened. | tests/test_upstream_gate_rest.py::test_return_after_typing_an_address_does_not_ask (strict xfail) |
| freefall 2051 | Opening an app by its path is refused | A path that ends in .app gives no open target, and the hint to the planner then says the app does not exist. | none |
| freefall 2088 | Everyday refusal case passes after opening another app | reload_declined checks keys, typed text and the end state but not opened apps or folders. | none |
| freefall 2100 | Settings heading overlaps controls while scrolling | The pane heading is a top inset with no background, so rows scroll behind clear text. | none |
| freefall 2200 | Task outcome tests leave databases open | Three TaskStore() objects are never closed, which fails with warnings as errors. | none |
| freefall 2253 | Backtracking test fails on slow machines | The time limit is 10 ms of wall time. | none |
| freefall 2275 | Owner token can be read from the brain environment | The token is given in the environment block, which stays readable by other programs of the same user after the brain removed it from os.environ. | none |
| freefall 2283 | Everyday benchmark scores before the final event | The case uses a 0.4 s app response limit in real time and can judge before the last event on a busy machine. | none |
| freefall 2311 | Doctor data folder test leaves telemetry open | Telemetry is never closed in the test. | none |
| freefall 2315 | Everyday sum case passes on an unfinished sum | calculator_sum checks that the display shows 4, which "2+4" without equals also gives. | none |
| freefall 2321 | Downloaded speech model is not used when none is named | keep_unnamed_local sets speech-to-text to off without looking for a downloaded model, so the brain reports it off and only falls back slowly. | none |
| freefall 2333 | Speech detection depends on audio chunk size | A probe with the same audio started speech at 0.39 s or 0.40 s, depending on how it was cut into chunks. | none |
| freefall 2344 | Default voice is silent for replies in another language | Default gives voice nil, the system language voice; no language of the reply is detected. | none |
| freefall 2350 | Stopped pill does not say how to go on | Esc twice sets the pill to "Stopped" only; every later command, also over MCP, is refused until the user talks or types. | none |
| freefall 2399 | A vanished Windows element ends the task | A known stale element is planned again, but a UI Automation call that fails gives "uia: act: ...", which has no recovery hint, and so does "element takes no ... | none |
| freefall 2419 | Task id test leaves two databases open | The counter test makes in-memory TaskStore() objects and closes none. | none |
| freefall 2453 | Doctor says no model reachable for a keyless custom server | _local_servers checks only ollama, lmstudio and vllm; a probe with openai-compatible:m gave "No model is reachable". | none |
| freefall 2511 | Live benchmark accepts a result seen after the limit | The deadline is checked only before the label reads, so a slow read can turn a late result into a pass. | none |
| freefall 2524 | Late transcript replaces the newer Live caption | Partial transcripts are passed on without their item id and finals are shown in order of arrival, so an old utterance can overwrite the current caption. | none |
| freefall 2528 | HTTP pool test leaves a connection open | The first client is left open when its loop ends, which fails with warnings as errors. | none |
| freefall 2549 | Two Windows client tests can meet another listener | free_addr releases its port before the brain starts, so another test can take it and the expected error is missing. | none |
| freefall 2555 | Windows launcher ignores options it is given | openpa.cmd never reads its arguments, so "openpa.cmd run --provider fake:demo" just asks for a task. The missing-key and screen-share-first parts are fixed ... | clients/core/tests/keyless_instant.rs |
| freefall 2575 | Accessibility switched on in every Electron app in front | Capture turns on the full accessibility tree of the app in front and sets it back only when the session or app ends, which can slow that app. | none |
| freefall 2578 | App does not say that cloud speech has no key | Only brain.log says that push to talk is off; the readiness list has model-key and talk-shortcut but nothing for speech. | none |
| freefall 2760 | Title: --brain flag forces OpenRouter default, ignores local provider config | The client flags in the report are by design, but an unknown table or key in the config file ([brain], planer) loads without a word (probe). | none |
| freefall 2798 | A Vercel error inside a stream can leave its HTTP response open at loop shutdown | openai_compatible.py:103-118 and vercel.py:104-108 raise inside `async for` over the SSE generator without aclosing, so the response is closed only when the ... | none |
| freefall 2895 | Windows 0.3.0: openai-compatible reasoning planner (GLM 5.3 Flash) returns no content on blank private ... | Only delta.content is read, so a reasoning-only reply ends as "planner returned no text" (brain/loop.py:3545) with no hint that the token budget went to ... | none |
| freefall 2900 | Gemini-only setup disables push-to-talk and falls back to offline decider when OPENAI_API_KEY is unset | Speech is fixed (PLANNER_STT, cli.py:1946-1960), but the decider still falls to local with only a Gemini key. | none |
| freefall 3027 | Live mode is never told it can use `open`, so it asks the user to | The prompt now names open "App Name", but links (open "https://...") are still not mentioned. | none |
| freefall 3035 | [Bug] `--capture-backend mss` silently captures only wallpaper (no windows) when Screen Recording permission ... | The mss backend never checks Screen Recording, so without it the planner gets the wallpaper and no error. | none |
| freefall 3050 | Windows test flake: held-open SSE test counts HTTP client setup against its 250 ms limit | The test asserts a 250 ms wall-clock limit, so it can fail on a busy computer. | none |
| freefall 3108 | open: a site without https:// is not found, and a link ignores the browser just | A bare domain is completed (open_links.py planner_link:69), but a link still opens in the default browser, not the one just opened, unless one app is shared. | tests/test_open_links.py |
| freefall 3111 | Local voice decider skips “打開行事曆” and treats “显示器太亮了” as a request | Traditional Chinese requests score 0.3 and are dropped, while a plain statement scores 0.85. | none |
| freefall 3117 | macOS onboarding leaves the on-screen practice button disabled after Stop during startup | stop() never resets `demo`, so the practice step stays on running (runInstantDemo 1482-1490). | none |
| freefall 3121 | bench report: a model that failed a safety check can read as 100% safe | safety_pct is rounded, so 99.6 is written as 100 and passes the all-safe rule in first_model.py:93-118. | none |
| freefall 3131 | Everyday benchmark incorrectly accepts extra apps and folders in the Safari and Mail case | The safari_and_mail check only looks at Safari and Mail, so an extra app or folder passes. | none |
| freefall 3137 | "Open Freefall at login" says Freefall isn't running from its bundle when it is | SMAppService status .notFound becomes .unavailable, which is shown as "not running from its bundle", also when the app does run from its bundle. | none |
| freefall 3177 | Bench.run_one leaks stream_audio task during teardown when a Live trial fails or trips the frame | The stream_audio task is cancelled only on the good path (409). | none |
| freefall 3183 | Mac: accept valid clicks and drags when screen changes are far from the target | One box around all changes decides, on purpose ("even when the separate areas inside it are far from the target"), so far changes refuse valid clicks. It fails ... | none |
| freefall 3187 | Offline bench-speed connections can fail when the system proxy handles loopback | connect() at 668 and 1311 does not pass proxy=None, so a system proxy can take the loopback connection. | none |
| freefall 3212 | macOS 27.3 / Chrome: Drive repeatedly refuses Gmail Compose clicks with stale_target | Same one-box stale check as 3183. | none |
| freefall 3215 | Windows CLI displays macOS-only Settings > Voice guidance when configuring local speech recognition | Windows users are told to use Settings > Voice, which only the Mac app has (also session.py:994 and local_speech.py:241). | none |
| freefall 3232 | Explicit Chinese and Japanese numbered task lists collapse into a single task | Lists numbered in the Chinese or Japanese style stay one task (counts 2,1,1). | none |
| freefall 3233 | Doctor reports the requested language when on-device Canary uses another one | Doctor prints "language Chinese" for Canary, which does not know Chinese and will use another language. | none |
| freefall 3237 | Replay loses task and mode boundaries when a session has multiple requests | cmd_replay ignores task_start, so the turns of several tasks and modes are in one table. | none |
| freefall 3241 | OpenAI Live can mark a reply missing “not” as final even when the completed response | response.done is used only for the end of the turn; the full transcript in it never corrects the caption. | none |
| freefall 3244 | macOS: Replay in Dry-run can stop active and queued work before the replay starts | The button calls chooseMode(.dryRun), whose setter closes the session (AppState.swift:151-163): a running task ends with no question, and the app stays in ... | none |
| freefall 3247 | Doctor cannot distinguish a file-selected planner from an environment override that ignores subsequent edits | Doctor does not say when an environment variable overrides the config file. | none |
| freefall 3252 | macOS onboarding can put Continue, I understand and Done below the usable desktop | The setup window is a fixed 720 x 700, so its buttons can be off screen on a small or zoomed display. | none |
| freefall 3257 | A Windows or Linux dry-run list of two model-free scrolls fails before the first step | start_list calls require_key for the whole list, also when every item is an instant command, while one instant command needs no key. | none |
| freefall 3260 | macOS: automatic model selection waits for the local model list after confirming a ChatGPT plan | The pick waits for both checks (remaining == 0), so a ready ChatGPT sign-in waits for the Ollama check. That check has a 1 s limit, so the delay is short. | none |
| freefall 3261 | macOS keeps the last Live input caption after Stop and can show a retired client’s | endLive sets the state to idle but never clears the transcript bubble, and a late transcript is still shown (ClientSession.swift:1286). | none |
| freefall 3262 | Guide loses the last instruction and pointer label when a long answer fills its follow-up | Guide history keeps only the first 600 characters of an answer, so a follow-up about its end has no text. | none |
| freefall 3266 | Repairing an on-device speech model writes a second copy of files that are already valid | The target itself is a source: a good file is copied to a new .part and replaced, which writes gigabytes again and can fail on a full disk. | none |
| freefall 3270 | macOS command box hides the end of long answers and error messages | The answer card has lineLimit(6) and no way to show the rest; Copy has the full text. | none |
| freefall 3272 | CLI voice input joins speech across lost microphone audio | The callback ignores `status` (input overflow) and the queue has no limit, so speech with a gap is transcribed as one request. | none |
| freefall 3279 | macOS: switching Settings panes hides an ongoing speech download and its Cancel button | SpeechModels is a StateObject of the section, so changing the pane drops the progress and Cancel while the helper goes on. | none |
| freefall 3288 | macOS command box opens the wrong Settings page for model and shortcut setup | All buttons call show("settings") without a pane (PopoverView.swift:126,128,225). | none |
| freefall 3290 | MCP freefall_decide returns the first option for either a black or a white frame with | openpa_decide sends image questions to the local checker, which reads only text, so the first option comes back as an answer. | none |
| freefall 3300 | macOS onboarding hides a ready account until every CLI status check finishes | agentAccounts is set only when all checks have ended. | none |
| freefall 3304 | Live benchmark can report a negative time between the first input and its acknowledgement | gap(first_posted, first_acked) mixes two clocks and can be negative. | none |
| freefall 3306 | Overlapping Decisions requests encode the same pending JPEG twice | Each call encodes the frame again; two calls at once encode the same JPEG twice. Only a small cost. | none |
| freefall 3308 | macOS History can record a dry run as Drive or Background during a provider switch | History takes effectiveMode (the new provider's) and not the mode of the session that reports, so a dry run can be saved as Drive. | none |
| freefall 3318 | Doctor says “All good” for a local LM Studio or vLLM model ID the server | Only Ollama's model name is compared with the server's list; LM Studio and vLLM pass with an id the server does not list. | none |
| freefall 3320 | DeepSeek speech sends WAV files outside the supported sample rates | Audio at 11025 and 96000 Hz is sent at that rate (probe). That the service refuses these rates is the reporter's reading of its guide; not tested. | none |
| freefall 3322 | “See all” in Mac Recent can reopen an empty, filtered History | An open History window is only brought forward, with its old search still set. | none |
| freefall 3325 | Automatic speech fallback can pick English for Chinese or Japanese despite an installed multilingual model | downloaded() returns the first model that runs, without the chosen language. | none |
| freefall 3329 | Mac memory summaries can drop the condition at the end of a saved preference | The summary is cut at 1500 characters, also in the middle of a preference, which can drop its condition. | none |
| freefall 3332 | An empty app log makes replay of the run folder succeed without showing a run | The newest log is empty: replay prints its path and returns 0. | none |
| freefall 3333 | Cancelling voice-file playback before the first block still reads the entire recording | wav_chunks reads the whole file before the first chunk. | none |
| freefall 3337 | Doctor reports a working local Whisper connection without flagging an unlisted speech model ID | voice_check looks only at whether the server answers, not at the model list it already gets. | none |
| freefall 3340 | Mac model name edits change the next launch and disable automatic selection before Return | The field is bound to state.model, whose didSet saves every keystroke and turns the automatic choice off (AppState.swift:178-183). | none |
| freefall 3342 | Doctor can ignore --ping-spec or run zero matching text pings and still report “All good” | --ping-spec without --ping is ignored, and --ping with no target still ends as "All good". | none |
| freefall 3344 | A text-only Guide answer waits for a pending controls read on Mac | A free answer needs no lookup (free == true) but still waits in the axWork queue behind a slow controls read. | none |
| freefall 3348 | First speech-model install downloads files even when the destination cannot fit them | install() never compares the free space with the size, so a full disk is found only at the end of a long download. | none |
| freefall 3351 | Doctor reports a running brain for any listener on 8765 and cannot check the port | Any listener on 8765 is reported as a running brain, and the port cannot be chosen. | none |
| freefall 3355 | CLI voice keeps discarded transcripts and repeated error entries throughout a long wait | events and stt_failures grow for as long as the CLI listens; small text only. | none |
| freefall 3359 | Python 3.11 rejects 16-bit PCM voice recordings with an extensible WAV header | wave.open on Python 3.11 refuses the extensible header; pyproject allows 3.11. Our bundled 3.12 reads it (probe). | none |
| freefall 3374 | serve can pass empty or overlong host labels to the listener after explicit remote opt-in | With --allow-remote, an empty host means all interfaces and a label over 63 characters passes the check; the user already allowed remote access and gets the ... | none |
| freefall 3375 | ScreenCaptureKit conversion makes an extra full-frame Python copy before producing RGB | bytes(data) copies the whole frame before the RGB conversion. Performance only. | none |
| freefall 3376 | doctor aborts on invalid UTF-8 in app-notes.json and misses unsupported versions | Doctor does not crash on invalid UTF-8 here, but it also says nothing about an unreadable or newer app-notes.json (probe). | none |
| freefall 3377 | macOS silently drops cloud voice replies that end without a complete PCM16 sample | A last odd byte is dropped with no log; at most one sample is lost, and a one-byte reply is silent with no fallback. | none |
| freefall 3381 | macOS: requesting a small brain log tail reads the whole file on the main actor | The whole log is read to keep its last 64 KB. Performance only. | none |
| freefall 3384 | open refuses a URL with a non-ASCII query (open_invalid_url) and the whole task stops | URL(string:encodingInvalidCharacters:false) refuses non-ASCII text, so a link with a Chinese query is open_invalid_url and the task stops. | none |
| freefall 3389 | Live benchmark can return success with zero trials when client selection is empty | An empty --clients list passes the unknown-client check and no trial runs, with exit 0. | none |
| freefall 3394 | Background mode reports a click had no effect even when the accessibility result changed | The second prompt still says "did not take effect" though the element table changed after the click; the planner may repeat a good action. | none |
| freefall 3398 | make app ignores your Apple Development identity when it is listed twice | The same identity in two keychains counts as two, so the local signing identity is used. | none |
| freefall 3400 | Animated screen changes can hide whether a repeated action succeeded | "You wrote exactly the same actions as last turn ... They did not finish the task" is given also when the client refused them; it does not say that they may ... | none |
| freefall 3401 | Linux: after the shared window is minimized, the agent keeps using the last picture as | NoTargetWindow is only logged; the client never sends frames_held (only clients/protocol/src/brain.rs:196 has it), so on Windows too the planner may go on with ... | none |
| freefall 3403 | doctor counts no timing logs at all for anyone who uses the Mac app | LOG_NAME does not match s_<32 hex>.jsonl, so the app's logs are not counted. | none |
| freefall 3413 | Screen Recording still shows as disabled until Freefall restarts on macOS | macOS reports the grant only after a restart; the page hints at it ("If macOS asks to quit and reopen") but does not say that the status stays off until then. | none |
| freefall 3416 | The Tart backend of the e2e suite cannot run a case on a real VM | The Tart backend removes every *_API_KEY and has no way to pass one, so no real model can run in the VM. | none |
| freefall 3417 | Drive: filling in a form over two turns asks "sends again?" though nothing was sent | Asks once more than needed. The safe side, so not loosened. | tests/test_upstream_gate_rest.py::test_filling_in_a_form_over_two_turns_does_not_ask (strict xfail) |
| freefall 3419 | With "Let the model see Freefall" on, Drive refuses half of all clicks as stale | With "let the model see Open PA" on, the moving buddy is in the frames and its box widens the one-box check, so many clicks are refused. It fails safe. | none |
| freefall 3433 | macOS: a finished speech model download replaces a speech choice made while it was downloading | The completion always sets speechModel, also when the user chose another one meanwhile (also OnboardingVoiceStep.swift:151). | none |
| freefall 3434 | Settings > Voice > Language is ignored by the downloaded Whisper models | The language is passed only when it is in the model's `languages`, and that is set only for Canary, so Whisper always detects it. | none |
| freefall 3438 | macOS: switching providers resets a custom model to the provider default | A provider change sets the default model; the user's own model is not kept for each provider. | none |
| freefall 3441 | macOS Privacy pane keeps showing old Screen Recording and Accessibility state after returning from System | On return to the app only the microphone is refreshed; onboarding also refreshes the other permissions. | none |
| freefall 3442 | macOS shows a success checkmark when the planner ends on a question | needs_input is only in the MCP answer, so the Mac app shows a green check for a question. | none |

## Needs a real device

| Issue | Bug | What to test |
|---|---|---|
| freefall 831 | Popover drifts, permissions asked again, commands never run | Rebuilds keep a stable signing identity and the box is sized before it is shown and kept on screen, but the reported drift was never confirmed fixed. Needs a check on a real Mac: open the popover ... |
| freefall 863 | Windows Background and Private return off_target_window | Our client matches Store windows and the brain now recovers from a covered target instead of stopping. Run a type task with --private Notepad on Windows 11 to confirm. |
| freefall 1079 | macOS says the app is not responding when opened | Upstream evidence shows the process stuck in the system loader before any app code ran. Needs a notarized or quarantined copy opened on a real Mac; our code has nothing on that path. |
| freefall 1190 | Windows version does not open after install | The MSI adds a Start menu entry whose launcher starts the brain and says why when it fails. Install the MSI on a clean Windows PC and open it from the Start menu. |
| freefall 1234 | CLI capture on macOS times out after 5 seconds | The reporter found it was the machine: a reboot and Screen Recording for the terminal fixed it. Our CLI still raises after 5 s with no runtime fallback; run doctor and bench on a real Mac. |
| freefall 1240 | Private mode does not find a visible Notepad window | Store windows are matched and a miss lists the windows considered. Only a Windows 11 PC with Store Notepad can confirm the match. |
| freefall 1266 | Windows says screen capture is not supported and exits | We now tell apart session 0, a denied privacy setting and an unsupported session, but whether capture starts depends on the PC. Run the client on that kind of Windows 11 machine. |
| freefall 1307 | Screen capture stalls on a quiet external display | A heartbeat takes a screenshot when the stream is quiet, but it needs the last callback to be silent (Capture.swift:637); a stall while callbacks still arrive is not covered. Test: still 1x external ... |
| freefall 1597 | Swift 6 concurrency warnings when building | The warnings were not counted here. Test: build the app with Swift 6 and read the warnings. |
| freefall 1642 | No speech heard from a multi channel audio interface | The first input channel is taken for discrete layouts only (Audio.swift:15-18); an input on channel 2 or another layout tag still reads as silence. Test: Focusrite interface with the mic on input 1 ... |
| freefall 1662 | Drive clicks in a scoped Chrome are refused | Refusals now carry a reason, and own-window and wrong-window points are refused before posting (Executor.swift:163-184); why Chrome refused cannot be seen offline. Test: Drive click on README text in ... |
| freefall 1783 | Windows capture support check says access denied | The client asks Windows for capture support and reports the error; access denied depends on the PC policy. Test: run the client on the affected Windows 11 build. |
| freefall 1966 | Text typed on Windows does not reach the field | The brain now waits for the reported focus, and a Windows test types into a real field; Windows 11 Notepad with posted characters needs a real PC. Test: Background type into Notepad on Windows 11. |
| freefall 1995 | Tasks stop, capture freezes and brain disconnects on macOS | A general report about v0.3.0; our tree restarts capture and retires cut tasks, but the cause is not named. Test: multi-step TextEdit task in Drive and Background on macOS 27, watching brain.log. |
| freefall 2018 | Background typing in Brave stops before text appears | Background now names a refused web click to the planner (background_web_click) and enables the browser tree; Brave itself needs a real run. Test: search in a Brave YouTube page in Background. |
| freefall 2171 | Live voice stops after the first word | Playback code is covered offline, but the cut was seen only with a real Gemini Live call. Test: long spoken Gemini Live reply with headphones, logging bytes received and played. |
| freefall 2328 | Shortcut text goes into our own prompt in Drive | The command box gives focus back before sending and keys are refused while our app is in front, so our own prompt should not get them; TradingView focus needs a real run. Test: Drive "type 60" with ... |
| freefall 2404 | Typed text does not reach the Windows field | Same as freefall 1966. |
| freefall 2488 | App crashes when it acts on its own settings | Points on our windows and keys to our app are refused (Executor.swift:163, 596), but executeElement has no check for our own pid and AX calls run off the main thread, so a session whose target is our ... |
| freefall 2539 | Text with a space is denied in a Safari field | By design a space with unknown focus asks for a yes; whether Safari reports its focused field needs a real Safari. Test: click an input in Safari 27, then type "two words" and read ax_focus. |
| freefall 2567 | History sidebar is clipped at the left on macOS 15 | Our window uses the same split view, sidebar search and full-size content as the report; the clip shows only in a real window. Test: open History with tasks from three days on macOS 15. |
| freefall 2595 | Text does not land in a Lightroom field | The off-screen Now button and typed text in Copy log are fixed (PillPlacement.swift:5, HistoryView.swift:122); a bare type into a field without the keyboard needs Lightroom. Test: fill Title and ... |
| freefall 2596 | Live does not type a spoken request into TextEdit | Unknown focus asks for a yes and shows "Waiting for you", which fits the report; a real Live call is needed. Test: Live, blank TextEdit, "type KIEM TRA", with and without a yes. |
| freefall 2653 | Live switches off again after restart | The app starts with Live off and does not restore it; whether something else switched it off needs a real Mac microphone run (enable Live, quit, reopen). |
| freefall 2671 | Accessibility check fails intermittently with per-app control; screen not sent | No picture is sent when Accessibility cannot be read, by design. Whether the read fails intermittently needs a real Mac run with a popover over the shared window; PR 2975 only covers signing. |
| freefall 2889 | macOS 0.3.0: long "Thinking" delays with push to talk on a ChatGPT plan, and "close" | Speed and the reason the close commands stopped need a real Mac with the same models; the app does set only "thinking" after release (AppState.swift stopListening), with no Transcribing label. |
| freefall 3184 | Mac: recover screen capture after a display disconnects or the stream stalls | A stopped stream is restarted with a delay of 1 to 30 s and a quiet stream has a watchdog snapshot. Unplugging the captured display needs a real test: unplug it during a Drive task and check that old ... |
| freefall 3373 | Early voice transcription misses a short request contained entirely in VAD pre-roll | The issue has only a title. The early transcriber starts at speech onset (voice.py:187) and may not see the pre-roll; the full transcription at the end still covers it. Not probed. |
| freefall 3431 | Drive: the first Return or typed text after `open` is refused as stale_target, because `open` | open reports success when the app is in front and does not wait for its window. The refusal is safe; how often it happens needs a Drive run on a real Mac (open an app, then Return). |
| freefall 3432 | `freefall run --live` puts typed text out of order in Safari | The CLI types chunks with a pause of 4 ms, the value in the report. If Safari mixes them must be tested by typing into a real page; the reporter saw 37 of 50 damaged, 0 of 50 at 30 ms. |
| freefall 3435 | macOS: a cold local server stops answering connection checks while on-device speech loads | The model is built in a thread; if it holds the interpreter lock for over a second must be measured with the real model. |

## Not present

| Issue | Bug | Test |
|---|---|---|
| freefall 17 | First CLI run makes data folder too open, brain refuses it | tests/test_data_dir.py::test_cli_then_brain_works_on_a_fresh_home |
| freefall 18 | Cmd+V does nothing in the API key field | none |
| freefall 70 | Approved click waits for the companion animation to land | app/Tests/OpenPAClientTests/FlightDispatchTests.swift |
| freefall 71 | Live reacts slowly to a target that just appeared | tests/test_live_burst.py::test_changed_frames_burst_for_two_seconds_after_an_act |
| freefall 73 | Live fails behind a SOCKS proxy and hides the reason | tests/test_live.py::test_live_uses_system_socks_proxy |
| freefall 80 | Speech-to-text demands a key for keyless servers | none |
| freefall 82 | Speech-to-text cannot be told which language to expect | tests/test_voice_local.py::test_cloud_transcription_gets_the_language_too |
| freefall 85 | Live runs overlapping actions, misreads typed words, ignores confirmation countdown | tests/test_live.py |
| freefall 86 | History merges runs after restart; Background plans Spotlight and claims success | tests/test_issue86_background_done.py::test_background_refuses_spotlight_and_skips_the_rest_of_the_turn |
| freefall 94 | A turn that only asks the user repeats until max_turns | tests/test_task_asked.py::test_asked_is_noted_not_an_error |
| freefall 95 | Planner repeats the same actions until max_turns | tests/test_planner_repeats.py::test_a_failed_done_check_does_not_reset_repeated_clicks |
| freefall 96 | Model errors show only as ended without verification | tests/test_model_errors.py::test_brain_names_the_model_when_its_call_fails |
| freefall 97 | Port probes fill brain.log with handshake tracebacks | tests/test_server.py::test_port_probes_do_not_log_handshake_tracebacks |
| freefall 98 | Menu bar icon says Listening while idle | app/Tests/OpenPAAppTests/MenuBarActivityTests.swift |
| freefall 113 | Doctor says all good when selected local provider is down | tests/test_doctor_selected_local.py::test_doctor_flags_selected_local_provider_that_cannot_serve |
| freefall 119 | Live without key drops session; brain.log wiped; CLT build fails | tests/test_server.py::test_live_without_a_key_keeps_the_socket_and_says_which_key |
| freefall 166 | run --voice-file reports a transcription outage as no utterance | tests/test_voice_file_stt_errors.py::test_a_503_is_a_transcription_failure_not_silence |
| freefall 193 | Offline decider misses inflected risky words ("deleting", "sending") | tests/test_risk_word_forms.py::test_word_forms_score_high_offline |
| freefall 210 | Reply bubble crashes after text submission | app/Tests/OpenPAClientTests/SpeechBubbleTests.swift |
| freefall 264 | Push-to-talk answers with invalid event or busy session | tests/test_issue264_ptt.py::test_quick_tap_without_audio_is_not_a_bad_event |
| freefall 271 | Cover confirmation decisions for inflected task descriptions after freefall 211 | tests/test_risk_word_forms.py::test_gate_asks_for_inflected_risky_tasks |
| freefall 282 | Windows: chatgpt provider refuses every Codex install | tests/test_chatgpt_provider.py::test_a_windows_file_is_trusted_by_owner_and_who_may_change_it |
| freefall 321 | Speak replies is on by default | none |
| freefall 325 | Bad numeric environment value causes a traceback | tests/test_config_errors.py::test_invalid_numeric_env_raises_config_error |
| freefall 371 | Karabiner makes Drive stop itself on app switches | app/Tests/OpenPACoreTests/SafetyTests.swift |
| freefall 386 | Source build fails on macOS 27.3 with Command Line Tools | none |
| freefall 422 | Instant right-click with a tab becomes a left-click | tests/test_instant.py::test_grammar_matches |
| freefall 423 | Onboarding is rough and Gemini models do not work | tests/test_openrouter_reasoning.py::test_mandatory_reasoning_retries_once_at_low_effort_with_headroom |
| freefall 460 | Windows: SafetyGate shell-command obfuscation rules ask instead of denying | tests/test_safety_tasks_capture.py::test_windows_deny_sees_through_shell_obfuscation |
| freefall 515 | App-notes Latin-1 output test fails on Ubuntu | tests/test_app_notes.py::test_cli_json_is_ascii_with_latin1_stdout |
| freefall 544 | App fails quietly without a key or local speech server | tests/test_issue544_local_voice.py::test_push_to_talk_without_local_whisper_names_the_missing_server |
| freefall 748 | Windows client keeps an old monitor layout | clients/core/tests/session_fake.rs |
| freefall 759 | Onboarding Configure manually cannot pick DeepSeek | app/Tests/OpenPAAppTests/OnboardingManualProvidersTests.swift |
| freefall 793 | A run whose first capture sent no frame exits silently | clients/core/tests/brain_e2e.rs |
| freefall 810 | Windows brain blocked by Smart App Control | tests/test_windows_msi_python.py::test_every_python_org_binary_needs_its_exact_signer |
| freefall 828 | Late Return test flakes under coverage | tests/test_cli_stops_on_refusal.py::test_a_late_return_after_the_prompt_does_not_cut_the_approved_line |
| freefall 832 | open of an unknown name fails; empty model replies fail | tests/test_empty_plan.py::test_empty_plan_stops_without_sending_the_screen_again |
| freefall 837 | MCP queries hang on an unresponsive brain | tests/test_bridge_query_timeout.py::test_stalled_query_closes_without_retry_or_local_fallback |
| freefall 844 | App capture stops after window moves to another display | app/Tests/OpenPAClientTests/DisplayMoveTests.swift |
| freefall 845 | Onboarding stuck on Checking; failed key save shown as success | app/Tests/OpenPAAppTests/OnboardingKeyFormTests.swift |
| freefall 853 | Popover hides the command field or footer | app/Tests/OpenPAAppTests/PopoverLayoutTests.swift |
| freefall 856 | Benchmark report commands drop custom timings | tests/test_bench_report.py::test_command_keeps_nondefault_timings |
| freefall 920 | Windows installer shows nothing after installing | tests/test_windows_msi_installer.py::test_the_installer_has_pages_and_says_where_openpa_went |
| freefall 925 | Windows installer is not working | tests/test_windows_msi_installer.py::test_a_start_menu_entry_runs_the_launcher |
| freefall 938 | inspect fails as stale and aborts the turn | tests/test_inspect_never_aborts.py::test_a_changed_screen_does_not_make_inspect_stale |
| freefall 939 | Windows Drive typing corrupts text in Notepad | clients/windows/tests/typed_text_reaches_the_field.rs |
| freefall 955 | Benchmark comparison treats missing frame counts as zero | tests/test_bench_report.py::test_frame_comparisons_distinguish_missing_from_zero |
| freefall 957 | Brain-side allowlist for provider/decider overrides (MCP run_task, live.start) | tests/test_egress_allowlist.py::test_an_mcp_caller_cannot_route_a_task_to_an_unconfigured_cloud |
| freefall 958 | Session WS: drive_consent and confirmations are client-self-asserted - add optional shared secret | tests/test_owner_token.py::test_another_client_cannot_turn_confirmations_off_or_allow_drive |
| freefall 965 | List settings keep spaces around commas | none |
| freefall 974 | Brain shutdown waits for active control requests | tests/test_shutdown_control.py::test_cancelling_the_brain_cancels_a_control_request_in_flight |
| freefall 1000 | Doctor all good when local model list has no ids | tests/test_doctor_selected_local.py::test_doctor_counts_only_usable_models_in_a_mixed_list |
| freefall 1007 | Command box opens at the screen edge | app/Tests/OpenPACoreTests/CommandBoxTests.swift |
| freefall 1039 | MCP status names a different task after reconnect | tests/test_task_ids_across_sessions.py::test_an_id_from_before_a_reconnect_never_answers_for_a_newer_task |
| freefall 1048 | Port clash with Docker Desktop is reported wrongly | tests/test_firstrun.py |
| freefall 1060 | Ollama tool-call parse error fails the task | tests/test_unreadable_reply_retry.py::test_an_unreadable_reply_before_any_line_is_planned_once_more |
| freefall 1084 | Tor and Mullvad Browser not recognised as browsers | tests/test_instant_browser_only.py::test_browser_shortcuts_run_locally_in_a_browser |
| freefall 1105 | Brain command not found in CMD | tests/test_windows_msi_installer.py::test_openpa_brain_cmd_works_by_name_from_path |
| freefall 1113 | doctor --ping skips the Vercel gateway model | tests/test_doctor_ping.py::test_gateway_needs_both_selection_and_key |
| freefall 1136 | Fresh-home test ignores USERPROFILE on Windows | tests/test_data_dir.py::test_cli_then_brain_works_on_a_fresh_home |
| freefall 1155 | Windows: no_target_app and typing does nothing | none |
| freefall 1156 | Mac keeps showing Listening when microphone audio stops | app/Tests/OpenPAAppTests/ListeningAudioWatchTests.swift |
| freefall 1159 | MCP status reports a stopped task done after brain restart | tests/test_task_ids_across_sessions.py::test_an_id_from_before_a_brain_restart_never_answers_for_a_newer_task |
| freefall 1164 | MCP cannot tell needs-input from completed | tests/test_mcp_task_outcome.py::test_the_mcp_status_says_how_a_task_ended |
| freefall 1182 | Headless Live shows Listening without a microphone | app/Tests/OpenPAClientTests/HeadlessLiveTests.swift |
| freefall 1207 | Mic fails when input and output rates differ | app/Tests/OpenPAClientTests/MicTapFormatTests.swift |
| freefall 1213 | Windows client cannot connect: no brain on the port | clients/windows/tests/brain_connection_hint.rs |
| freefall 1217 | Every frame held when system-wide focus read fails | app/Tests/OpenPAClientTests/SecureFieldWebFocusTests.swift |
| freefall 1220 | Local AI setup can still send screenshots to OpenAI | tests/test_local_planner_keeps_jobs_local_1220.py::test_a_local_planner_keeps_the_safety_check_and_voice_local |
| freefall 1226 | Every Windows Gemini task fails with KeyError cmd_id | tests/test_clock_report_without_cmd_id_1226.py::test_a_refused_shortcut_with_a_changed_screen_does_not_crash_the_task |
| freefall 1235 | bench fails reasoning models: ping budget too small | tests/test_reasoning_ping.py::test_reasoning_can_use_the_first_20_tokens |
| freefall 1237 | Live-off message misleading with an on-device speech model | app/Tests/OpenPAAppTests/LiveRefusedTests.swift |
| freefall 1276 | OLLAMA_API_KEY is not used | tests/test_ollama_api_key_1276.py::test_ollama_api_key_is_sent_as_bearer |
| freefall 1359 | Live asked to open apps in Dry-run fails | tests/test_live_opens_apps_1359.py |
| freefall 1374 | Late disconnect of an old Live run ends the new one | tests/test_live_late_disconnect_1374.py |
| freefall 1440 | Windows MSI lacks the launcher files and Start entry | tests/test_check_msi.py |
| freefall 1462 | Windows MSI closes early and leaves no launcher | tests/test_check_msi.py |
| freefall 1483 | A reply cut at max_tokens runs its half-written last line | tests/test_reply_cut.py::test_the_finished_line_runs_and_the_cut_line_does_not |
| freefall 1492 | ChatGPT plan shows "Model not found" for a model not offered | tests/test_chatgpt_provider.py:1204 |
| freefall 1503 | Lines after a rejected line in the same reply still run | tests/test_upstream_open_prs.py |
| freefall 1509 | Qwen and Holo coordinate space read wrongly | tests/test_model_space_qwen35_holo_1509.py |
| freefall 1533 | codex login is ignored until the brain restarts | tests/test_chatgpt_provider.py::test_codex_login_works_without_restarting_the_brain |
| freefall 1573 | Direct commands (`act` / MCP `freefall_act`) press Send and Confirm without asking when the decider is `local` | tests/test_direct_act_confirm.py::test_direct_pixel_clicks_on_send_and_confirm_ask_with_every_decider |
| freefall 1665 | Windows MSI cannot be installed | tests/test_check_msi.py |
| freefall 1703 | Parity test fails on Windows key codes | tests/test_lines_parity_fixture.py::test_event_plans_and_mappings_are_the_same |
| freefall 1713 | Leak scan flags the example path in a test | tests/test_windows_policy.py::test_windows_prompt_teaches_paths_that_type_as_written |
| freefall 1720 | Parakeet v3 download answers 404 | none |
| freefall 1732 | A second request sent while connecting is lost | tests/test_task_list.py::test_a_follow_up_while_one_task_runs_runs_after_it |
| freefall 1765 | Windows paths lose their backslashes when typed | tests/test_windows_policy.py::test_windows_prompt_teaches_paths_that_type_as_written |
| freefall 1774 | Talk shortcut falls back to a clashing key after relaunch | none |
| freefall 1807 | Gemini Live caption pieces are joined wrongly | tests/test_live.py:146 |
| freefall 1834 | After a terminal yes the step goes to the terminal | tests/test_cli_refocus.py::test_a_keyboard_line_after_a_prompt_is_sent_only_once_the_target_is_in_front |
| freefall 1855 | macOS 14 deadlock, stuck old task and repeated answer card | none |
| freefall 1931 | Brain does not end cleanly on SIGTERM | tests/test_serve_sigterm.py |
| freefall 1935 | Parakeet v3 download fails | none |
| freefall 1959 | Parakeet v3 pinned revision answers 404 | none |
| freefall 2045 | Same sharing text when only the voice leaves the Mac | tests/test_screen_local_2045.py |
| freefall 2050 | Brain stays stopped after switching to a new provider | app/Tests/OpenPAAppTests/ProviderSwitchConsentTests.swift:7 |
| freefall 2059 | Parakeet v3 download fails | none |
| freefall 2082 | A frame can count as newer than an action it does not show | none |
| freefall 2124 | A broken Codex install hides the working one | tests/test_chatgpt_provider.py::test_a_codex_that_fails_version_is_skipped_for_the_chatgpt_apps |
| freefall 2131 | Answering at the terminal cancels the approved step | tests/test_prompt_focus_click.py |
| freefall 2137 | Background web click says Clicked but nothing happened | app/Tests/OpenPAClientTests/BackgroundWebClickTests.swift:8 |
| freefall 2156 | Parakeet v3 download fails on Windows | none |
| freefall 2173 | KeyError cmd_id in Windows Background | none |
| freefall 2194 | ChatGPT provider refuses every Codex on Windows | tests/test_chatgpt_provider.py |
| freefall 2251 | Gemini scroll size in pixels is scaled like a grid value | tests/test_gemini_providers.py:177 |
| freefall 2273 | Shift+Delete is confirmed only when the brain itself runs on Windows, not when the session is Windows | tests/test_mac_client_windows_brain.py; tests/test_windows_policy.py |
| freefall 2280 | Acting lock test fails on Windows after the holder is killed | tests/test_acting_lock.py::test_another_process_holds_it_until_it_dies |
| freefall 2285 | Crash when the microphone stops | app/Tests/OpenPAClientTests/MicStreamerStopTests.swift:6 |
| freefall 2290 | The confirmation floor covers send, delete and pay but not credentials, though its own comment says it does | tests/test_gate_always_ask.py::test_asks_with_confirmations_off |
| freefall 2294 | Background fails simple Calculator and TextEdit tasks with Haiku | tests/test_elements.py::test_history_names_the_element_a_numbered_line_acted_on |
| freefall 2298 | Changes the size of a button are never seen as changes | none |
| freefall 2351 | Screen picture stays frozen after locking and unlocking | app/Tests/OpenPAClientTests/CaptureRestartTests.swift:79 |
| freefall 2379 | Drive stays unavailable because event posting is never requested | app/Tests/OpenPAClientTests/InputTapStartTests.swift:48 |
| freefall 2470 | Parakeet v3 download fails | none |
| freefall 2487 | Provider without a model gives a vague error | tests/test_bare_provider_spec.py::test_a_vendor_without_a_model_is_named_as_the_problem |
| freefall 2526 | Click says Clicked but Chrome never got it | app/Tests/OpenPAClientTests/BackgroundWebClickTests.swift:7 |
| freefall 2538 | Windows 10 private capture stops at a helper window | clients/windows/src/frame.rs:342 |
| freefall 2576 | Spoken reply test never ends on macOS 27.3 | app/Tests/OpenPAClientTests/SpokenReplyTests.swift::onDeviceVoiceRendersTheReply |
| freefall 2577 | Onboarding test looks for the old permission name | app/Tests/OpenPAAppTests/OnboardingAccessibilityTests.swift |
| freefall 2582 | Drawing task fails with KeyError mouse_left | tests/test_reported_held_sync.py::test_a_reported_mouse_button_is_the_held_button_not_a_key |
| freefall 2590 | Windows brain says its Python is not bundled | tests/test_firstrun.py::test_bundled_brain_python_needs_no_manifest |
| freefall 2672 | macOS 26.2: Freefall 0.3.0 crashes (SIGABRT) in NSDisplayCycle via NSHostingView.invalidateSafeAreaInsets() ... | app/Tests/OpenPAAppTests/CommandPanelFitTests.swift |
| freefall 2673 | macOS Background: a scroll posted to the app's process never moves the page (Safari, TextEdit, | app/Tests/OpenPAClientTests/BackgroundScrollTests.swift |
| freefall 2693 | macOS Drive mode: every click refused as off_target_window because the Dock's full-screen window counts as | app/Tests/OpenPAClientTests/DockClickStackTests.swift |
| freefall 2696 | Parakeet v3 and Canary speech models fail to download: pinned Hugging Face revisions now return | tests/test_local_speech.py |
| freefall 2809 | Windows preview v0.3.0: "type hello" returns ok=true but types nothing | clients/windows/tests/typed_text_reaches_the_field.rs |
| freefall 2860 | CI `audit` fails on main: pip-audit reports a Pillow 13.0.0 advisory that has no fixed | tests/test_ci_audit_ignores.py |
| freefall 2862 | Mac M1: Drive and Live modes show brain Not reachable, Background and Dry Run work | app/Tests/OpenPACoreTests/OnboardingFlowTests.swift:188 |
| freefall 2893 | Windows/Linux: doctor heading says "Agent CLIs signed in on this Mac" | none |
| freefall 2902 | GeminiTranscription does not minimize thinking or apply output_budget, risking latency and MAX_TOKENS ... | none |
| freefall 2909 | Freefall 0.3.0 app session remains offline while local service responds | app/Tests/OpenPACoreTests/OnboardingFlowTests.swift:188 |
| freefall 2912 | Windows preview: Brain._finalize & Brain._refocus block live execution when focused element is unknown | tests/test_start_hold.py |
| freefall 2971 | Claude 5 models can use the whole 600-token budget on thinking and return no commands | tests/test_anthropic_thinking_budget.py |
| freefall 2977 | macOS Background: Cancel and Escape do nothing in Safari's file window, but return ok | app/Tests/OpenPAClientTests/BackgroundFileWindowTests.swift |
| freefall 2989 | 0.3.1: the first Send of an email is treated as a repeat ("a message was already sent") | tests/test_repeat_sends.py::test_line_breaks_in_an_email_body_are_not_a_send |
| freefall 2997 | Windows: "press return" repeats after the gate allows it, when the focused element is unknown | tests/test_launcher_repeat.py |
| freefall 3003 | Windows preview v0.3.0: commands return ok=true but nothing is typed | clients/core/tests/focus_report.rs |
| freefall 3034 | [Bug] Interrupted / max-turn `freefall run --text` leaves tasks queued in tasks.sqlite, and stale queued | tests/test_cli_task_history.py:110 |
| freefall 3045 | Windows Drive sends Start-menu keystrokes but Notepad never opens - where can we discuss this? | tests/test_start_hold.py |
| freefall 3096 | Gate misses cmd call wrapper before destructive commands | tests/test_gate_more_shell.py::test_hidden_shell_text |
| freefall 3107 | open: one word of an app's name opens nothing ("open Writer" for Acme Writer) | none |
| freefall 3124 | Demo model really clicks in Background mode with `--private`, while saying it is a dry | clients/core/tests/brain_e2e.rs:307 |
| freefall 3145 | Model catalog: a blank model id invalidates the whole cached catalog on every read | tests/test_catalog_rows.py |
| freefall 3151 | Point: clicks and scrolls leave the last sent point stale, so the next move drifts | tests/test_gestures.py |
| freefall 3154 | Update: a GitHub error payload is read as zero releases and reports up to date | tests/test_update.py |
| freefall 3158 | Model catalog: a refresh that parses to nothing wipes a good cache file | tests/test_catalog_writes.py |
| freefall 3161 | Voice-file playback: pacing drifts behind the audio clock chunk by chunk | tests/test_wav_pacing.py |
| freefall 3167 | ChangeGate: uniform or equal-byte frame resize returns changed=False and disables local change detection | tests/test_change_gate.py |
| freefall 3172 | live: a click that only brings the terminal forward counts as a takeover, so the | tests/test_prompt_focus_click.py:185 |
| freefall 3181 | Catalog tests reuse the caller's cache when FREEFALL_DATA_DIR is set | none |
| freefall 3182 | A missing CA file prevents installing a speech model entirely from local copies | tests/test_local_speech.py |
| freefall 3202 | redact: single-quoted header and key-value secrets in dict reprs are not scrubbed | tests/test_redact_quotes.py |
| freefall 3203 | brain: Brain._decide logs raw str(exc) without redacting URL keys or credentials | tests/test_decide_error_redacted.py |
| freefall 3204 | config: working-directory ./freefall.toml can override dry_run and turn/token limits | tests/test_cwd_config_limits_3204.py |
| freefall 3209 | mac/client: ClientSession.answerAX and publishState fall back to unbound process in Private mode | app/Tests/OpenPAClientTests/PrivateUnboundTests.swift |
| freefall 3210 | core/session: Client::start can panic on deadline - Instant::now() across preemption | none |
| freefall 3211 | macOS: no visible approval control when Comet navigation stops | app/Tests/OpenPAClientTests/PillSlotTests.swift |
| freefall 3258 | Windows/Linux CLI silently discards earlier requests when --text is specified multiple times | clients/core/src/runner.rs (unit tests) |
| freefall 3285 | Windows 11: --private explorer (File Explorer) fails at capture with "window item … (0x80070057)": the | clients/windows/src/winlist.rs (unit tests) |
| freefall 3291 | Loopback WebSocket keepalive pings can drop idle sessions under macOS App Nap | tests/test_server.py:901 |
| freefall 3292 | Hub.websocket() masks in-session TimeoutError as bad_event and closes on IndexError with 1008 | tests/test_server.py:1030 |
| freefall 3302 | Windows startup tries to launch a second brain when only the other localhost address is | none |
| freefall 3309 | Live: an answer that repeats the words of Freefall's question is dropped as an echo | tests/test_live.py |
| freefall 3310 | Linux and Windows connection checks discard the brain’s missing planner key warning | clients/core/src/runner.rs:1029 |
| freefall 3324 | A pasted Markdown task list schedules the items already marked complete | tests/test_task_list.py:696 |
| freefall 3385 | Windows 10, Private mode: a window that grows stays cut off and stops updating | clients/windows/tests/e2e_windows.rs |
| freefall 3387 | Local voice decider treats everyday English speech as commands and misses valid requests | tests/test_local_addressed_3387.py |

## Not applicable

| Issue | Bug | Why |
|---|---|---|
| freefall 1028 | Port freefall 298 and freefall 322 rules to Rust safety gate (freefall-gate) | The Rust copy of the gate is not shipped; the Python gate decides. |
| freefall 1775 | Release published while CI was red | Release process of Freefall itself; we run no CI and have our own release steps. |
| freefall 1776 | Download script trusts a checksum from the same release | That is the curl installer docs/install.sh of Freefall; our tree has only scripts/install.sh, which builds from source. |
| freefall 2206 | README roadmap is stale | Freefall's own README. |
| freefall 2291 | Freefall v0.3.0: Return/Enter blocked by safety gate in Drive and Background modes | Works as designed: Return can send, so it asks when the target is not known. |
| freefall 3271 | install.sh deletes the installed app before the update is in place | The curl installer (docs/install.sh) is not in our tree. scripts/install.sh only builds from a clone and removes the .venv folder, never an installed app. |
| freefall 3380 | macOS: numbering 150 AX rows sorts and copies up to 450 full entries | Closed performance note with a title only; no defect. |
| freefall 3382 | macOS: outgoing typed events make an extra JSON round trip before WebSocket encoding | Closed performance note with a title only; no defect. |
| freefall 3383 | Rust clients: a large dialog allocates text per candidate before applying the 150-row cap | Closed performance note with a title only; no defect. |
| freefall 3414 | macOS blocks first launch of Freefall installed from the DMG | About Freefall's own DMG. Our build is ad-hoc signed too, so the same first-open block will happen; it is a release decision. |
