# Deferred register — CA-02 prompt regeneration

Accepted as out of scope by the CA-02 closeout. Each is a real observation; none blocks the delivered
behaviour. Recorded so they are not lost.

| id | origin | observation | why deferred | next step |
|---|---|---|---|---|
| D-6 | CA-02 advisor review | Render provenance version 2 still omits pre-existing settings that change the output: `steps`, `sampler_name`, `scheduler`, `denoise`, `context_length`, `audio_context_length` and `ref_video_fps_1..3`. Changing one of those and re-queueing can reuse a checkpoint rendered with the old setting. | Pre-existing behaviour inherited from the base pack, not introduced here; widening the digest is a new provenance version and belongs in its own change with its own oracles. | Issue on the fork. |
| D-7 | CA-02 advisor review, user report | Motion Context ON is refused with enhancement by design, and the *quality* complaint about joins between 10-second clips is undiagnosed. | Separating the two was an approved scope decision. The diagnosis needs a controlled A/B (identical prompts, references, seed, settings and decode; only Motion differs) that costs real render time, which the test constraints forbid. | Issue #7. |
| D-8 | CA-02 code review R3 | `enhancementClientIdWaitMs` and `enhancementSerializerWaitMs` let a test shorten a production bound. Both have real production callers and real constants, so they are not test-only surfaces, but they are the only two such overrides. | Accepted as legitimate; recorded so a future reader does not mistake them for dead code. | None. |
| D-9 | CA-02 code review R2 | A copy-on-write re-resolve inside the publishing path can raise a validation error instead of returning a bounded payload, in the narrow case where another writer changed the record between resolve and publish. The focused oracle shows the record survives and the lock clears. | Rare, and the safety outcome (record kept, bounded failure surfaced on the next pass) holds. | Fold into the next change that touches the publishing path. |
| D-10 | user feedback round | The README documents that the system prompt is read-only when the picker is linked; the example graphs ship it empty so the shipped default instructions are used. A user editing that field on a graph with no link keeps full control. | Documented behaviour, not a defect. | None. |
