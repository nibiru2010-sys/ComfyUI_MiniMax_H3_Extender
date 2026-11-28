# Gate receipts — CA-02

Brokered runs only (`callagent test run`). A receipt is valid for the commit it names and only when the workspace was clean; every row below records `workspace_head_commit` and `workspace_dirty: false`.

Lanes: Python fast-default `-m "not quarantine and not veryslow and not doc_contract" -n 6 --dist worksteal`; Python VerySlow `-m "veryslow and not quarantine"` (governed zero-lane when empty — native code 5, broker `failed`, recorded as zero-selection not as a pass); JavaScript `node --test` over every tracked `tests/*.test.mjs`.

| Stage | Commit | Python fast | VerySlow | JavaScript |
|---|---|---|---|---|
| Stage 5.5 all-units baseline | `c3f526752dcee4a698033d422e85c1b5cac61707` | `6dd5a936427849fa8bc0c6726da02dc5` — 256 selected = 256 executed, passed | `c600623110eb4b28b2512753118a5c30` — 0 selected, code 5, zero collection errors | `122fadbb20da47a4adc6fbfebfbd6515` — passed |
| Wave 1 (steps 01, 02) | `265da1c1f0bd77669374890433e63b7d01788a42` | `30c94ab02a714a439af188666588acd6` — 311 selected = 311 executed, passed | `6f15f26ee25b4a36a53343a40e23c71b` — 0 selected, code 5 | `5609b934a3944c438b10a04cc0b12862` — 44 pass |
