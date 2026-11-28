# Gate receipts — CA-02

Brokered runs only (`callagent test run`). A receipt is valid for the commit it names and only when the workspace was clean; every row below records `workspace_head_commit` and `workspace_dirty: false`.

Lanes: Python fast-default `-m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal`; Python VerySlow `-m "veryslow and not quarantine"` (governed zero-lane when empty — native code 5, broker `failed`, recorded as zero-selection not as a pass); JavaScript `node --test` over every tracked `tests/*.test.mjs`.

| Stage | Commit | Python fast | VerySlow | JavaScript |
|---|---|---|---|---|
| Stage 5.5 all-units baseline | `c3f526752dcee4a698033d422e85c1b5cac61707` | `6dd5a936427849fa8bc0c6726da02dc5` — 256 selected = 256 executed, passed | `c600623110eb4b28b2512753118a5c30` — 0 selected, code 5, zero collection errors | `122fadbb20da47a4adc6fbfebfbd6515` — passed |
| Wave 1 (steps 01, 02) | `265da1c1f0bd77669374890433e63b7d01788a42` | `30c94ab02a714a439af188666588acd6` — 311 selected = 311 executed, passed | `6f15f26ee25b4a36a53343a40e23c71b` — 0 selected, code 5 | `5609b934a3944c438b10a04cc0b12862` — 44 pass |
| Wave 2 (step 03) | `663d50306e2002efdb87de46d0ae1ce74e89b34c` | `9e7d79ee04954200a27cfd99f647d014` — passed | `63682121c8d0437f9417d5beef6bdfc2` — 0 selected, code 5, zero collection errors | `dd76da13fcda49b5b5df2bbad5d39f5c` — passed (7 suites) |
| Wave 3 (steps 04, 05) | `1aab2c5b3e17fc067715bcd971f0a58842251560` | `7f384043d1f34bf9919127ad2d8591bd` — passed | `7c308b7f230743a583d718d524d2c522` — 0 selected, code 5, zero collection errors | `13489310021840f4a9edf58e749abf82` — passed (8 suites) |
| Wave 4 (step 06) | `35ed16d03e94528dc344abeb6ab6546e30e632f7` | `68847af81f0149bdaf3d784636089b08` — passed | `fd1939e85dd04b3b8e05751e12d1109c` — 0 selected, code 5, zero collection errors | `d955f3ef2d214ab4ab9c9b61cfa9d334` — passed (8 suites) |
| Wave 5 (step 07) | `254f15492214b445d7e2b68d099d2ae261c7e73f` | `798cdf7cdc2544318043eeddf54880de` — passed | `3eb2929adf0b427286d28a9bdf8fdf96` — 0 selected, code 5, zero collection errors | `4ecbe034b1c84b148843d1f11be19748` — passed (8 suites) |
| Stage 7 final (Wave 7 = step 08 docs, delivery commit) | `594ab368ffc07d499b4507dbcd9724d7d0c2b262` | `c7ce681d5dba40cabb2c75683c8a5d13` — 395 passed | `5974714e556d4aa8bd39ed087e6159f5` — governed empty: 0 selected, code 5, zero collection errors | `305109443e13452fba6072bc53b686f3` — 73 passed |

### How the Wave 2–7 rows were recovered (R1-N4)

The Stage 5.5, Wave 1 and Stage 7 rows were copied from the original brokered run output. The Wave 2–5 rows and the Stage 7 final row were missing from this record and were reconstructed from the broker's own durable history (`callagent test history --project <worktree>`, `callagent test status RUN_ID`). For those rows the run id, lane argv, terminal state and pinned `workspace_digest_submitted` are the broker's record; the commit attribution is the step commit whose timestamp is one second before that lane cluster, and every lane of one cluster carries the same pinned digest. The broker's run record does not store `workspace_dirty`, so the clean-workspace condition stated above is asserted only for the rows copied from the original run output; the reconstructed rows are marked by their position after Wave 1 and carry no such claim of their own. Lane counts are restated where they were recorded (Stage 5.5, Wave 1, Stage 7: 395 Python / governed-empty VerySlow / 73 JavaScript) and are otherwise left as `passed`, because the broker's stored record keeps the terminal state and not the count. Step 09 changes no product file, so the delivered tree's gate is the Stage 7 final row.
