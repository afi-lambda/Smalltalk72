<!-- openai/gpt-6.2-sol, 2026-12-18 21:13, effort high, usage {'prompt_tokens': 1370, 'completion_tokens': 2736, 'total_tokens': 4106, 'cost': 0.0307835, 'is_byok': False, 'prompt_tokens_details': {'cached_tokens': 0, 'cache_write_tokens': 1367, 'audio_tokens': 0, 'video_tokens': 0}, 'cost_details': {'upstream_inference_cost': 0.0307835, 'upstream_inference_prompt_cost': 0.0034235, 'upstream_inference_completions_cost': 0.02736}, 'completion_tokens_details': {'reasoning_tokens': 1638, 'image_tokens': 0, 'audio_tokens': 0}} -->

**Do C next, but make it a held-out reassembly test, not a general assembler project.** The pilot showed that alignment can recover plausible bindings at useful scale. It did not yet show that a binding fitted in one fragment predicts the instruction word in another. That is the cheapest result that would change what I’d do next.

### 1. What to build and what it should produce

Make a draft `SMDISP.SYMS` for one small test. Fit the bindings using one trusted assembly unit, freeze them, then assemble a fragment in another unit whose start can be located without using the bindings under test. Pick a fragment with several shared names and, if possible, uses that are not copies of the same macro expansion. The deliverable is a word-by-word comparison at fixed addresses, with **exact matches, mismatches, and unsupported words** counted separately. Don’t let a mismatch trigger a new anchor or a revised binding in the same test.

Build only the dialect that those fragments exercise: exact encodings for their instructions and modifiers; operand expressions, indirection, and address modes; labels and equates with the right scope; and any origin, data, or location-counter directives that determine word positions. For `SLE`, `SGT`, and `SLT`, use an exact expansion established outside the test fragment or leave those words unscored. A wildcard can help locate a fragment; it cannot count as a predicted word. No general macro processor or linker yet.

If a directive or anchor blocks that test, do **one bounded A investigation** on `CLEAR.SR` or `BLKMV.SR`, whichever has the better independently supported entry point. Produce a first-divergence record: source line, image address and decoded word, expected word or shape, and evidence for a specific cause. “Still unexplained” is an acceptable result; a resynchronization chosen because it improves the score is not. I’d defer B until the use sites tell you whether to look for an address, an immediate value, or something else. One bookkeeping correction: there are **six** untrusted walks, not five—`TURTL.SR` plus the five short walks.

### 2. What the pilot changes about the independence concern

The 21 cross-file agreements are stronger than a same-site fit. The 14-of-14 agreement with the earlier derivation is stronger still **to the extent that it did not reuse the same source-to-word correspondences**. Using the same image is not itself a problem; using the same observations to decide what a name denotes is.

The filter addresses a different problem: it limits evidence from walks that have probably lost alignment. It does not make retained files independent, and “zero conflicts” describes the observations left after filtering and scoping, not all observations. Two files can still repeat one expansion, and the pooled map was built from the files now cited in support of it. A leave-one-file-out rerun is worth doing, but if you already inspected all those sites while tuning the rules, call it a **retrospective prediction check**. A previously unexamined fragment, with rules and bindings frozen before comparison, would be a cleaner test.

### 3. The failure mode I’d watch for

**The right word can come from the wrong kind of definition.** For example, exact reassembly of a reference to a page-zero cell can establish the address used at that site without establishing whether the missing include equated a name to an existing cell, allocated that cell, or specified its initial contents. Those are materially different reconstructions even if the tested instruction words are identical. Mark such entries as recovered operand bindings; don’t silently promote them to recovered storage declarations.

### 4. What would count as done

Start with **24/24 source-referenced external names resolved for the stated display build**, not 24/24 entries in `SMDISP.SYMS`. Give each name a verified disposition: supplied by surviving source, supplied by the recovered include, or supplied by another dependency. The three names with surviving declarations still need to resolve correctly; `FONT` may be outside the include’s remit, but it isn’t outside the display build’s remit.

Then report **verified external-reference sites / all external-reference sites in the 22 sources** for that build, with unsupported and untested sites visible in the denominator. I’d call the include recovery functionally complete when every dependency assigned to it is resolved and all its in-scope uses reproduce the expected encodings. That would establish sufficiency for the surviving sources, not recovery of unused definitions or the original include text.

### 5. The sentence I’d sign

I’d replace “confirmed” with “yielded the same value” and qualify the zero-conflict claim. I’d also omit “independent” unless you can document what evidence the earlier method did not share.

> Instruction-level alignment of five surviving source files to the running Smalltalk-72 image inferred 55 external symbol bindings, covering 17 of the 24 external names referenced by the 22 display-editor source files. Of the 55, 21 yielded the same value in more than one file, and no conflicting values remained after alignment filtering and file-local scoping. All 14 cross-file bindings for which an earlier derivation was available agreed with it.
