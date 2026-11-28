; Original NROM homebrew. Move the gold cross onto the green diamond.
.segment "HEADER"
.byte "NES", $1A, 1, 1
.res 10, 0

.segment "ZEROPAGE"
player_x: .res 1
player_y: .res 1
target:   .res 1
buttons:  .res 1
speed:    .res 1

.segment "CODE"
reset:
    sei
    cld
    ldx #$FF
    txs
    inx
    stx $2000
    stx $2001
    stx $4010
    stx $4015
    lda #$40
    sta $4017
    bit $2002
    jsr vblank
    jsr vblank

    lda #$20
    sta $2006
    lda #0
    sta $2006
    ldy #4
clear_page:
    ldx #0
clear_tile:
    sta $2007
    inx
    bne clear_tile
    dey
    bne clear_page

    lda #$3F
    sta $2006
    lda #0
    sta $2006
    ldx #0
load_palette:
    lda palette,x
    sta $2007
    inx
    cpx #32
    bne load_palette

    lda #$FF
    ldx #0
hide_sprites:
    sta $0200,x
    inx
    bne hide_sprites

    jsr reset_positions
    lda #1
    sta $4015
    lda #$1E
    sta $2001

game_loop:
    lda player_y
    sta $0200
    lda #1
    sta $0201
    lda #0
    sta $0202
    lda player_x
    sta $0203

    ldx target
    lda target_y,x
    sta $0204
    lda #2
    sta $0205
    lda #1
    sta $0206
    lda target_x,x
    sta $0207

    jsr vblank
    lda #0
    sta $2003
    lda #2
    sta $4014
    lda #0
    sta $2005
    sta $2005

    lda #1
    sta $4016
    lda #0
    sta $4016
    ldx #8
read_pad:
    lda $4016
    lsr a
    rol buttons
    dex
    bne read_pad
    lda buttons
    and #$10
    beq set_speed
    jsr reset_positions
set_speed:
    ldx #1
    lda buttons
    bpl remember_speed
    ldx #3
remember_speed:
    stx speed

    lda buttons
    and #$08
    beq down
    lda player_y
    cmp #$12
    bcc down
    sec
    sbc speed
    sta player_y
down:
    lda buttons
    and #$04
    beq left
    lda player_y
    cmp #$D8
    bcs left
    clc
    adc speed
    sta player_y
left:
    lda buttons
    and #$02
    beq right
    lda player_x
    cmp #$0A
    bcc right
    sec
    sbc speed
    sta player_x
right:
    lda buttons
    and #$01
    beq collect
    lda player_x
    cmp #$EE
    bcs collect
    clc
    adc speed
    sta player_x

collect:
    ldx target
    lda player_x
    eor target_x,x
    and #$F0
    bne next_frame
    lda player_y
    eor target_y,x
    and #$F0
    bne next_frame
    inx
    txa
    and #7
    sta target
    lda #$9A
    sta $4000
    lda #$80
    sta $4002
    lda #$19
    sta $4003
next_frame:
    jmp game_loop

reset_positions:
    lda #$78
    sta player_x
    sta player_y
    lda #0
    sta target
    rts
vblank:
    bit $2002
    bpl vblank
    rts
interrupt:
    rti
target_x: .byte $D4,$24,$B4,$44,$74,$C4,$34,$A4
target_y: .byte $74,$34,$B4,$94,$44,$24,$C4,$54
palette:
    .byte $01,$11,$21,$30, $01,$11,$21,$30, $01,$11,$21,$30, $01,$11,$21,$30
    .byte $01,$28,$38,$30, $01,$2A,$3A,$30, $01,$16,$26,$30, $01,$11,$21,$30

.segment "VECTORS"
.word interrupt, reset, interrupt

.segment "CHR"
.res 16, 0
.byte $18,$18,$18,$FF,$FF,$18,$18,$18
.res 8, 0
.byte $18,$3C,$7E,$FF,$FF,$7E,$3C,$18
.res 8, 0
