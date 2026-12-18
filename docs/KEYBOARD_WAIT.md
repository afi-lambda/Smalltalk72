# What the CPU runs while it waits for a keystroke

Hand-written; numbers come from `python3 tools/kb_wait.py --verify` (4/4 checks pass).

After reset the emulator starts at `0o20474`, runs ~51 800 instructions of boot/init, and then
the CPU never leaves one loop until a key arrives: the Alto get-character routine `TTGETC`
in `interpreter/ALTINIT.SR` and its helper `KBCKC` ("KEYBOARD READER"). Over the waiting
phase (548 187 instructions of a 600 000-step run) **100 %** of executed instructions fall
inside the two ranges below.

## The loop as the image has it

```
0o25772  LDA 0,.+141     KBCKC:  read pointer PR   (0o26133)
0o25773  LDA 1,.+141              write pointer PW  (0o26134)
0o25774  SUBN 0,1,SNR             compare the two
0o25775  JMP 0,3                  equal → return no-skip (queue empty)
0o25776  LDA 2,@.+140             → 0o26136 = .QBASE (queue base)
0o25777  ADD 0,2
0o26000  LDA 0,0,2                AC0 = waiting character
0o26001  JMP 1,3                  non-empty → skip
...
0o26037  STA 3,.-125     TTGETC:  save return (ALRET at 0o25712)
0o26040  LDA 0,@156      CKI:     read @.EVAL (cell 0o156 → 0o7667)
0o26041  LDA 1,.+7                .TRAP word at 0o26050
0o26042  SUBN 0,1,SNR             eval trap set?
0o26043  JMP .-25                 → KBINTC at 0o26016 (0o26015 is NOP)
0o26044  JSR .-52                 → 0o25772 KBCKC
0o26045  JMP .-5                  → 0o26040 (spin while queue empty)
0o26046  JSR .-44                 → GETC at 0o26001
0o26047  JMP @.-135               → JMP @ALRET
```

## The source

`interpreter/ALTINIT.SR`:

```
KBCKC:  LDA 0,PR            ; skip-if-active
        LDA 1,PW
        SNE 0,1             ; compare queue pointers
        JMP 0,3             ; no skip if idle
        LDA 2,@.QBASE
        ADD 0,2
        LDA 0,0,2
        JMP 1,3             ; skip if active (AC0 = waiting char)
GETC:   LDA 0,PR
        INC 0,1             ; advance queue pointer
        LDA 2,MODP
        SLT 1,2
        SUB 2,1
        LDA 2,@.QBASE
        ADD 0,2
        LDA 0,0,2           ; get next char from queue
        STA 1,PR            ; after LDA!! (race prob with I60HZC)
        JMP 0,3
TTGETC: STA 3,ALRET
CKI:    LDA 0,@.EVAL        ; have to check the interrupt in this loop
        LDA 1,.TRAP
        SNE 0,1
        JMP KBINTC          ; was set!
        JSR KBCKC
        JMP CKI             ; wait for input
        JSR GETC
        JMP @ALRET
.TRAP:  JSRII .-1           ; storing this into .EVAL causes a JMP to KBINTC
```

`KBINTC` at `0o26016` matches the source's keyboard interrupt (`LDA 0,.NOP; STA 0,@.EVAL;
JSR @.SRET; JMP .+2; JMP .-2`): it clears the eval trap and pops to top level.

## The emulator side

`~/nova-emulator-st72/nova_emulator.py` `put_kb()` writes into the same queue:

- page-zero cells: `KBPR` = `0o26133`, `KBPW` = `0o26134`, `KBMODP` = `0o26135` (= `0o100`),
  `KBQ` = `0o26136`; the base pointer lives at `mem[mem[KBQ]]` = `0o7326`.
- at idle `PR = PW = 0o60`, so `KBCKC` returns no-skip and `CKI` spins.
- `put_kb('A')` advances `PW` to `0o61`; `KBCKC` then skips, `GETC` dequeues the character
  (`AC0 = 0o101`), and the routine returns through `JMP @ALRET`.
- ESC (27) does not enter the queue: `put_kb` writes `.ATRAP` into the `.EVAL` cell, which is
  the branch `CKI` takes at `0o26043` to `KBINTC`.

## Verify gate

`python3 tools/kb_wait.py --verify` → 4/4:

1. wait loop inside `TTGETC`/`KBCKC` (100 % of the waiting phase)
2. queue empty at idle (`PR == PW`)
3. `GETC` dequeues the injected character
4. ESC reaches `KBINTC`
