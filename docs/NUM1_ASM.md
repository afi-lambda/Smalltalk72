# The `3+4` evaluator as a Nova assembly listing in Python

Hand-written; numbers from `python3 tools/num1_nova.py --verify` (6/6 checks pass). This is
the experiment suggested by reading `TYPING_3PLUS4.md`: can the kernel's numeric path for
`3+4` be written in Python in a form close to the Nova assembler and shown to be the same
code as the image?

`tools/num1_nova.py` has two parts:

1. **A tiny assembler** for Nova-style source lines — labels, `.ORG`, `.WORD`, `NAME = value`
   equates, MRI (`LDA`/`STA`), jumps (`JMP`/`JSR`/`ISZ`/`DSZ`, `@` indirect, `N,3` index
   form, `.+n`/`.-n`), and the ALU mnemonics. Encoding is delegated to the dialect encoder
   in `tools/reassemble.py`, so the same rules learned from the sources apply.
2. **Two listings of the same `NUM1` path**:

## The listing (as written in the tool)

```
        .ORG  0o1254
        LDA   2,OPIX        ; AC2 = operator index found by the TAB1 search
        LDA   1,VAL1        ; AC1 = right operand ("4"); AC0 holds "3" already
        JSR   .+1           ; set AC3 = address of the next word
        ADD   2,3           ; AC3 = AC3 + OPIX
        JMP   2,3           ; dispatch on operator, args in AC0, AC1
        JMP   CHOKE         ; 0  &
        JMP   NUM20         ; 1  +
        JMP   NUM21         ; 2  *
        JMP   NUM22         ; 3  -
        JMP   NUM23         ; 4  /
        .ORG  0o1325
INTNR:  JSR   @.INTN        ; intern result in AC0
        JSR   @.SVLI        ; store it as the value
        JMP   @.ERET        ; pop and return
        .ORG  0o1341
NUM20:  ADD   1,0           ; addition
        JMP   INTNR
NUM21:  MOV   0,2           ; multiplication (ZER 0,0 = SUBC 0,0)
        SUBC  0,0
        JSR   @.LMUL
        MOV   1,0
        JMP   INTNR
NUM22:  SUB   1,0           ; subtraction
        JMP   INTNR
```

Assembled at the image's own addresses with the image's page-zero cells
(`OPIX 0o1340`, `VAL1 0o1442`, `.INTN 0o171`, `.SVLI 0o152`, `.ERET 0o157`,
`.LMUL 0o174`, `CHOKE 0o1220`, `NUM23 0o1352`), **all 22 assembled words equal the words in
`bkupmem.js`**:

```
1254 030464  LDA 2,.+64      1325 006171  JSR @171      1341 123000  ADD 1,0
1255 024565  LDA 1,.+165     1326 006152  JSR @152      1342 000763  JMP .-15
1256 004401  JSR .+1         1327 002157  JMP @157      1343 111000  MOV 0,2
1257 157000  ADD 2,3                                       1344 102460  SUBC 0,0
1260 001402  JMP 2,3                                       1345 006174  JSR @174
1261 000737  JMP .-41  (CHOKE)                             1346 121000  MOV 1,0
1262 000457  JMP .+57  (+)                                 1347 000756  JMP .-22
1263 000460  JMP .+60  (*)                                 1350 122400  SUB 1,0
1264 000464  JMP .+64  (-)                                 1351 000754  JMP .-24
1265 000465  JMP .+65  (/)
```

## The runnable version

The second listing is the same dispatcher placed at a low origin, with local cells
(`.INTN`, `.SVLI`, `.ERET`, `.ERR`, `.LMUL`) pointing at small stubs (`JMP 0,3` to return,
`STA 0,RESULT` to store, `JMP DONE` to stop) and a one-word prologue `LDA 0,NUM3`. The tool
tokenises the typed text `3+4` in Python (`["3","+","4"]`), looks `+` up in the operator
table copied from `CODE.SR` lines 81–93 (`& + * - / = # < <= >= > MOD` → index 1) and writes
`NUM3=3`, `VAL1=4`, `OPIX=1` into memory. It then executes the assembled words on
`nova_emulator.py`'s instruction semantics:

```
tokenise '3+4' -> ['3', '+', '4']; TAB1 index of '+' = 1 (OPIX)
run 3+4: NUM20 ADD 1,0 saw AC0=3 AC1=4 -> 7; RESULT=7
run 3-4: RESULT=65535 (0o177777)
```

`3-4` goes through slot 3 of the same table to `NUM22 SUB 1,0` and stores −1, confirming the
dispatcher is real and not hard-wired.

## Verify gate

`python3 tools/num1_nova.py --verify` → 6/6:

1. assembly of the listing equals the image word for word (22/22)
2. tokenise `3+4` and TAB1 lookup of `+` gives index 1
3. `3+4` runs through `NUM20 ADD 1,0` and stores 7
4. the ADD executed with AC0=3, AC1=4
5. `3-4` reaches `NUM22 SUB 1,0` and stores −1 (0o177777)
6. the dispatch table has `JMP NUM20/NUM21/NUM22` in slots 1/2/3
