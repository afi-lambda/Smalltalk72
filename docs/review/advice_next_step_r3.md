<!-- openai/gpt-6.2-sol, 2026-12-18 21:27, effort high, usage {'prompt_tokens': 1505, 'completion_tokens': 3138, 'total_tokens': 4643, 'cost': 0.035141, 'is_byok': False, 'prompt_tokens_details': {'cached_tokens': 0, 'cache_write_tokens': 1502, 'audio_tokens': 0, 'video_tokens': 0}, 'cost_details': {'upstream_inference_cost': 0.035141, 'upstream_inference_prompt_cost': 0.003761, 'upstream_inference_completions_cost': 0.03138}, 'completion_tokens_details': {'reasoning_tokens': 1960, 'image_tokens': 0, 'audio_tokens': 0}} -->

**Do A next, but stop after a draft, a source census, and one preselected whole-routine test.** Don’t expand to every trusted file yet. The census will tell you whether chasing an open name or repairing a rejected walk buys more coverage.

### 1. What the next step should produce

- **A draft `SMDISP.SYMS` with the 17 supported bindings.** Keep a separate disposition ledger for all 24 names, with provenance for each value and an explicit status for each of the seven unresolved names. A surviving declaration is a lead, not necessarily a recovered value. Don’t put placeholders in the include that the assembler could accept as real values.
- **A source-derived census of external-reference sites across all 22 files.** Include sites in rejected walks and sites that name unresolved symbols. Make it possible to sort the census by name and file; that’s what will let you rank B against C by the number of newly checkable sites.
- **One whole-routine run that reads the draft include itself**, not a parallel copy of the table in `BINDINGS.md`. Choose a routine with several uses of at least two draft bindings and a start fixed by a CODE entry or by source-derived layout from one. Freeze the draft, assembler rules, comparison span, and unsupported policy before looking at the target words. Report both word counts and external-site counts. Call it a pass if the predeclared external uses are verified and no supported word mismatches. Unsupported words elsewhere stay visible; a run that skips the external uses it was chosen to test is inconclusive, not a pass.

### 2. What the pilot actually established

The result is **49 exact out of 49 supported words, with 49 of 50 words supported**. That is useful evidence: the frozen DSPCH values and the implemented dialect produced exact words in other units without filling in `.ERR` from the pooled map. But this is stronger evidence for the *combined encoding and layout machinery* than for the include. A local jump can test a forward label without testing any external binding, and repeated calls through one cell don’t independently corroborate its address.

My earlier recommendation to keep the assembler bounded still stands. What I’d refine is the word *held-out*: freezing the bindings gives you a cross-file transfer check, but it doesn’t make FPCLAS independent of the alignment rules it helped tune. I’d also separate **24/24 dispositioned** from **functionally complete**. You can disposition a name as unresolved; that closes a ledger entry, not a build dependency.

A clean next hold-out doesn’t require a large corpus. It requires a target whose image words and alignment results did not inform either the rules or the bindings being tested. Reading its source as assembler input is fine; using its image to tune rules, choose a convenient span, or recover a binding is not. Check provenance for the pooled draft before choosing the target. If nothing suitable remains, report a leave-one-unit-out **binding** test under the already-developed dialect. That’s still useful, but it isn’t a clean hold-out of the whole method.

### 3. The failure mode I’d watch for

**An exact word can fail to distinguish the right binding from a wrong one.** If an operand emits only part of a value, two candidate values may produce the same bits. Likewise, matching `JSR @name` can verify the encoded reference to a local cell without verifying what that cell contains. Record what each comparison actually constrains. Don’t promote an operand match into proof of a full symbol value or an indirect target without evidence for that extra claim.

### 4. The statistic to publish

Publish **`V / N external-reference sites verified`**, with the remainder broken out as **mismatched, unsupported, and untested**.

Take `N` from the **22 sources for the declared display-build configuration**. Count one site per external-symbol occurrence in a value-requiring expression after active macro expansion: an instruction operand, data initializer, or assembly-time expression. An expanded use counts at each invocation; a comment, unused macro body, or bare declaration does not. Count a reference in an equate once at its defining expression; its downstream uses can supply evidence without becoming extra direct references. Unresolved names and files you can’t yet align stay in the denominator. If you can’t determine which conditional branches belong to the build independently of the recovered values, say the census is provisional rather than silently shrinking it.

Count a site in `V` only when the draft supplies the value and an independently anchored comparison checks the relevant emitted field or assembly-time effect. Separately identify how many verified sites were genuinely held out; the full census is a closure audit, not all independent prediction evidence. I’d use **“functionally complete for this display include”** only at `V = N`, with no unresolved required names and no mismatched, unsupported, or untested sites. That’s a claim about the include, not about runtime behavior or recovery of missing modules.

### 5. Wording I’d sign

> With external bindings frozen from `DSPCH.SR` and equates taken from the surviving `SMALL.OPS`, cross-file reassembly matched 49 of 50 instruction words exactly; one word was unsupported (`JSR @.ERR`), and none mismatched. The `FPCLAS.SR` fragment had previously informed alignment-rule development, so the combined result is not a clean hold-out. Separately, the pooled map records 100 bindings, 24 supported across files, with no conflicts observed in the accepted evidence. It supplies candidate values for 17 of the 24 external names referenced by the display sources.
