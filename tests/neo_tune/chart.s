| Original 320 x 224 test cartridge. No game, BIOS or third-party graphics.
    .long 0xfffc00,0x200
    .org 0x100
    .ascii "SEGA GENESIS    "
    .org 0x1a0
    .long 0,0xffff,0xff0000,0xffffff
    .org 0x1f0
    .ascii "JUE             "
    .org 0x200
    move.w #0x2700,%sr
    lea 0xc00000,%a0
    lea 0xc00004,%a1
    lea init,%a2
    moveq #18,%d0
1:  move.w (%a2)+,(%a1)
    dbra %d0,1b
    move.l #0x40000000,(%a1)
    move.w #32767,%d0
2:  move.w #0,(%a0)
    dbra %d0,2b
    move.l #0xc0000000,(%a1)
    lea palette,%a2
    moveq #15,%d0
3:  move.w (%a2)+,(%a0)
    dbra %d0,3b
    move.l #0x40200000,(%a1)
    lea tiles,%a2
    move.w #17919,%d0
4:  move.w (%a2)+,(%a0)
    dbra %d0,4b
    move.l #0x40000003,(%a1)
    moveq #1,%d0
    moveq #27,%d1
5:  moveq #39,%d2
6:  move.w %d0,(%a0)
    addq.w #1,%d0
    dbra %d2,6b
    moveq #23,%d2
7:  move.w #0,(%a0)
    dbra %d2,7b
    dbra %d1,5b
    move.w #0x8144,(%a1)
8:  bra 8b
init:
    .word 0x8004,0x8104,0x8230,0x833c,0x8407,0x856c,0x8600,0x8700
    .word 0x8800,0x8900,0x8a00,0x8b00,0x8c81,0x8d3e,0x8e00,0x8f02
    .word 0x9001,0x9100,0x9200
palette:
    .word 0,0x222,0x444,0x666,0x888,0xaaa,0xccc,0xeee
    .word 0x00e,0x0e0,0xe00,0x0ee,0xee0,0xe0e,0x48e,0xc80
tiles:
    .incbin "tiles.raw"
    .org 65536
