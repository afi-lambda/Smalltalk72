<!-- openai/gpt-6.2-sol, 2026-12-18 20:56, effort high, usage {'prompt_tokens': 2370, 'completion_tokens': 3370, 'total_tokens': 5740, 'cost': 0.0396235, 'is_byok': False, 'prompt_tokens_details': {'cached_tokens': 0, 'cache_write_tokens': 2367, 'audio_tokens': 0, 'video_tokens': 0}, 'cost_details': {'upstream_inference_cost': 0.0396235, 'upstream_inference_prompt_cost': 0.0059235, 'upstream_inference_completions_cost': 0.0337}, 'completion_tokens_details': {'reasoning_tokens': 2027, 'image_tokens': 0, 'audio_tokens': 0}} -->

**Next: recover a small, testable slice of `SMDISP.SYMS`.** Pick two independently locatable source fragments that use the same missing external, recover its binding from one, and predict the relevant image words in the other. Use just enough of the assembler dialect to make that prediction exact. The deliverable is a verified definition you didn’t have before, not another match for a routine you already understood.

## 1. Ranking and scope

1. **Option 2, with a small piece of option 1: recover bindings and test them by local reassembly.** Start with a caller you can locate without using the binding under test: an independently named entry or a distinctive sequence of already-understood instructions. For each candidate, distinguish the operand encoded in the instruction, the address of any indirection cell, and the value held in that cell. Fit the binding on one fragment, freeze it, then predict the words at a held-out use. Stop after a few verified definitions, or report that none of the sampled uses could be anchored independently. Either outcome tells you whether the method is worth scaling.
2. **Option 1: a general assembler.** Valuable once the pilot establishes what dialect and relocation support you actually need. Reassembling the 19 aligning routines would calibrate the tool, but matching already-understood code doesn’t by itself recover a missing definition. Conversely, a mismatch doesn’t tell you what the build changed until you’ve ruled out assembler semantics, relocation, and snapshot state.
3. **Option 4: prioritization.** Use it to choose the pilot, not as a substitute for recovery. Rank a table by how many files it would *newly unblock* after accounting for their other missing includes. “23 files require `SMDISP.SYMS`” is not “23 files become assemblable when it is restored.”
4. **Option 3: broader dynamic coverage.** Keep tracing for a specific question, such as which of two interpretations of an indirect dispatch is right. I would not build out UI state simply to raise the number of exercised primitives; that is a costly route to evidence about source-level names and equates.

I would deliberately not write a full replacement include, build the general assembler, or fix all ten computed-jump walks in this step. Use short anchored fragments; don’t make reliable whole-routine extents a prerequisite.

## 2. Arithmetic and CODE 43

- The groups sum to **69 files**, and the blocked counts sum to **49**: `4 + 22 + 6 + 17`. That leaves **20 files not blocked by these missing includes**—19 core and one animation—not necessarily 20 files already demonstrated to assemble. The list names nine missing tables. The **22,438 lines** and **226 externals** are reported inventory counts; the breakdown here does not independently verify them.
- **28 of 111** is **25.2%**, leaving **83 unnamed candidate cells**. The denominator is cells with plausible code pointers, not confirmed externals or distinct routines. The 101 distinct candidate targets are a different count.
- The CODE arithmetic is consistent: nine slots share the stub, one resolves to zero, and 46 slots remain. If those 46 resolve to distinct nonzero targets other than the stub, that’s **47 distinct nonzero targets including the stub**, not 47 implemented primitives.

**CODE 43 establishes a snapshot fact, not a link-time fact.** Report which quantity is zero: the table word or the contents of the cell it names. Then distinguish that observation from what the dispatcher does with zero. An unresolved link reference is one possible explanation, but so are a deliberate unused slot, a feature omitted from this configuration, or a cell left unset or cleared at runtime. The missing `SPLINE.SR` makes the link-time explanation plausible; it doesn’t discriminate among those possibilities. Even proving that dispatch cannot reach `SPLOT` through that slot would not prove that no `SPLOT` body exists elsewhere in the image.

## 3. The failure mode I’d expect first

**A wrong binding that reassembles perfectly because you chose it to make the words match.** For example, a name for a page-zero cell and a name for the routine it points to can be conflated if your reconstruction silently supplies the indirection. Related callers can also repeat the same macro expansion, making two agreeing sites less independent than they look.

Keep *locating the fragment*, *fitting the binding*, and *testing the binding* separate. Don’t tune the relocation or fragment alignment after seeing the held-out mismatch. And if two definitions genuinely produce the same evidence at every available use, record the ambiguity rather than choosing the one that looks more like the surviving tables. A compatible replacement definition is a useful recovery even when the original declaration is unknowable.

## 4. A source-denominated finish line

Track **verified bindings / required source-visible bindings**. Make a census for the chosen build groups of distinct missing names and their required roles—cell, address, constant, macro, and so on—keeping separate scopes separate. Freeze that census before scoring; count a referenced but missing macro as an unresolved requirement, not as zero requirements because it cannot expand. Credit a binding only when it passes a held-out use or an independent check. List build-specific and ambiguous items separately rather than dropping them from the denominator.

That gives you a cheap progress number. For **“the include recovery is done,”** I’d also want the file-level check: how many of the original **49 blocked extant files** assemble with the replacements in their intended configurations, without dummy definitions? Neither metric can establish that you recovered unused declarations, the original macro text, or the two lost source modules.

## 5. Publication wording

I’d replace “cross-validated” with the actual naming method, qualify the map as partial, and drop the link-time conclusion. I’d sign this:

> The saved Smalltalk-72 image yields a map of all 56 CODE slots, with 47 distinct nonzero targets including the shared stub. Source-to-image alignment supports 28 page-zero cell names; the analysis also identifies 12 length-prefixed message blocks with attributed print call sites and a partial code/data map. Nine absent include tables block assembly of 49 of the 69 surviving source files as archived. The CODE slot labeled `SPLOT` in the source resolves to zero in this snapshot; the image alone does not establish when or why.
