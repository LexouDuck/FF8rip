# ff8rip — batch model ripper for Final Fantasy VIII (PS1)

Rips the 3D models of the PlayStation version of Final Fantasy VIII into ready-to-upload
folders: one folder per model, each containing

| file | contents |
|---|---|
| `<name>.gltf` + `<name>.bin` | glTF 2.0: skinned mesh, **every animation as a separate clip** |
| `<name>.glb` | with `--formats glb`: the same in one binary glTF file |
| `<name>.dae` | with `--formats dae`: COLLADA 1.4.1: skinned mesh, skeleton, all animations on one timeline + `<animation_clip>` ranges |
| `<name>.obj` / `.mtl` | with `--formats obj`: static mesh in the bind pose |
| `<name>.blend` | with `--formats blend`: the glTF imported into Blender, saved (needs Blender: `--blender PATH`, on the PATH, or through `BLENDER`) |
| `<name>_texNN.png` | textures, used by all of the above |

plus a `manifest.tsv` listing every model (category, folder, file code, name, discs it was
found on, bone/triangle/texture/animation counts).

No file embeds its textures (The Models Resource rejects glTF/FBX submissions that do):
keep the PNGs next to the model files when moving them.

No GUI and no Blender needed (except for `.blend` files): plain Python 3.9+ with `numpy` and
`Pillow`.

## Install

```
pip install numpy pillow
```

## Usage

```
# all four discs at once (models found on several discs are ripped once)
python ff8rip.py "FF8 (Disc 1).cue" "FF8 (Disc 2).cue" "FF8 (Disc 3).cue" "FF8 (Disc 4).cue" -o ff8_models

# only some categories
python ff8rip.py "FF8 (Disc 1).cue" -o out --only monsters,party
python ff8rip.py "FF8 (Disc 1).cue" -o out --only field

# what would be ripped (folder and file, file code), without writing anything
python ff8rip.py "FF8 (Disc 1).cue" --list --only monsters

# more output: a traceback for each model that fails
python ff8rip.py "FF8 (Disc 1).cue" -o out -v

# other output formats (default: gltf alone)
python ff8rip.py "FF8 (Disc 1).cue" -o out --formats gltf,dae,obj

# every animation at 30 frames per second (default: the game's rates, 15 or 30)
python ff8rip.py "FF8 (Disc 1).cue" -o out --fps 30

# no animations (the texture animations stay)
python ff8rip.py "FF8 (Disc 1).cue" -o out --no-anims

# static models: no skeletons, the meshes frozen in their bind pose
python ff8rip.py "FF8 (Disc 1).cue" -o out --no-bones

# glTFs with the texture animations (for viewers that read KHR_animation_pointer)
python ff8rip.py "FF8 (Disc 1).cue" -o out --gltf-tex-anims
```

Inputs can be `.cue`, raw `.bin` (2352-byte sectors), `.iso`, `.bin.ecm`, an
`FF8DISCn.IMG` pulled out of a disc, or a sample zip (see below). `.ecm` images are decoded
to a temporary `.bin` (about 700 MB of free space per disc, `--tmp` picks the folder); the
checksum stored in the `.ecm` is verified. `.chd` / `.pbp` images must be converted to
`.bin/.cue` first (e.g. `chdman extractcd`).

## What gets ripped

| category (`--only`) | folder | contents |
|---|---|---|
| `monsters` | `BOSS/`, `ENEMY/` | every boss and enemy, named with its in-game name (several monsters share a name: those get their file code, e.g. `Edea_c0m088`); the bosses are listed in `names.py` (`BOSSES`), and some get who they are in their folder name (`Brothers_Minotaur`, `Seifer_Gunblade_c0m082`) |
| `party` | `PARTY_BATTLE/` | the battle models of the party and guests (Squall, Squall in SeeD uniform, Laguna in Galbadian uniform…), each holding the character's first weapon; both animate together |
| `weapons` | `WEAPON/` | every weapon model, e.g. `Squall_Lion_Heart/Squall-Lion_Heart.gltf`, animated on its own (Zell's gloves and Kiros' katals have no bones of their own: they come with their owner's skeleton) |
| `summons` | `SUMMON/` | the Guardian Forces and other summoned creatures that are skinned battle models: Quezacotl, Shiva, Siren, Pandemona, Doomtrain, Diablos, Odin, Gilgamesh (and his cape, helmet and arm), Boko, Angelo… with their animations. Some live inside the magic overlays (`magNNN.ovl`: Angelo, Carbuncle, Phoenix, MiniMog, Cactuar, Tonberry, Moomba…), as do props (Gilgamesh's Zantetsuken, Masamune, Excalibur and Excalipoor, Angelo's bone; exported double-sided, as their meshes aren't closed). A creature found in several files (Angelo in each of his abilities' overlays, Odin and Odin for Zantetsuken Reverse, Gilgamesh) is one model with all their animations, clips named after the file they come from (`mag086_anim_00`…). The GFs with a cinematic summon (Leviathan, Ifrit, Bahamut, Cerberus, Alexander, the Brothers, Eden) store their model as bare sections (skeleton, geometry, animations) inside their overlay or data files, and their textures as headerless pixel data and palettes (their places are listed in `summon.RAW_TEXTURES`); they come with their summon animations (the ones also fought as bosses have their boss model in `BOSS/`, with its battle animations); Leviathan's water pieces, Bahamut's close-up head, Diablos's sphere… go in their GF's folder |
| `field` | `PARTY_FIELD/`, `NPC/`, `OBJECT/`, `BOSS_FIELD/` | field map characters, files named with their internal code (`p020`, `o007`, `n005`; with a hash when several models share a code, `model_<hash>` when they have none): the main characters in `PARTY_FIELD/` (`Squall_d000`…, one per outfit/version; the children of the orphanage flashback go to `NPC/`) with **every distinct animation any field map gives them**; the NPCs in `NPC/`, in a folder named after the name heading their dialogue in the field scripts when one name clearly dominates (`Headmaster_Cid/p006`, `Chocoboy/p074`, `Garden_Faculty/p010`…), else after their code (`npc_<hash>` for those with none); props and vehicles in `OBJECT/`; the bosses' field models in `BOSS_FIELD/` (`Brothers_Minotaur/n005`, `Propagator_Red_4ce57d/n017_4ce57d`…). The bosses' names and a few hand-given names are in `names.py` (`FIELD_BOSSES`, `FIELD_NAMED`) |
| `stages` | `BG_BATTLE/` | battle scenery, files named by stage code (`a0stg000.gltf`…; the location is in `manifest.tsv`), in folders named by place (`layout.py`), static, one object per piece (`scenery_NN`, `ground_NN`, `objects_NN`, and the sky dome `sky_NN`); the stages no battle uses go to `UNUSED/`, with their location in the name (`a0stg039_Desert_Prison_UNUSED`), as does the `Dummy` monster |
| `world` | `WORLD/` | the world map: `World_map` (the whole 32 x 24-segment terrain, one object per segment `seg_NNN`, north towards -Z), `World_map_variant-…` (the segments the story swaps in: Esthar with the city still hidden, the Gardens' sites, Missile Base, D-District Prison, Lunar Cry crater; placed where they go, to overlay on the main map) and the world map's objects and vehicles (`Balamb_Garden`, `Galbadia_Garden`, trains, cars, `Ship`, `White_SeeD_ship`, `Lunatic_Pandora`, `Cactuar`…) |

Monsters, party members and weapons are ~1.65 m for Squall's battle stance; field models
put Squall at 1.77 m; stages use the battle scale. Everything is Y up, metres, facing +Z.

The bind pose (and the OBJ's pose) is the first frame of the idle animation. Animations
run at the game's rates: 15 fps for battle, 30 fps for field models (`--fps N` plays them
all at N, with the texture animations of battle and field models; those of stages and the
world map run on the game's clocks, not frames, and keep their timing).

### Animation clips

The game doesn't name its animations: it plays them from small byte-code programs, the
battle files' *animation sequences*, which the engine picks by number for each action.
Battle clips are named after the first sequence that plays them (`anim_NN_<what>`,
numbered in the game's order; several clips in a row often share a name, as a sequence
plays them one after the other):

- party members and weapons: the engine's fixed sequence for each action or state:
  `idle`, `low_hp` (kneeling), `ko`, `hit`, `hit_critical`, `ready`, `magic`, `item`,
  `attack`, `limit_break`, `summon_gf`, `draw_failed`, `run_away`, `victory`…
- monsters: `idle` and `entrance`, then the abilities whose sequences play them, named
  as in the game (`anim_13_Fart`, `anim_20_Needle`, `anim_03_Fire`; `attack` for the
  plain physical attack); hits, deaths and other script-driven moves stay unnamed
- field main characters: `anim_00_stand`, `anim_01_walk`, `anim_02_run` (the field
  engine's base animations), then every other animation the field maps give them

The sequence op codes and the meaning of the party sequences are HobbitDur's research
(FF8 Modding Wiki; FF8 Ultimate Editor). The ability names come from `kernel.bin`.

Field main characters also get `_default`: the rest pose (a T-pose) stored in their
`.mch` file. Battle models have no stored rest pose (their skeleton's rest rotations are
all zero, which folds the limbs into a line), so they have no `_default`.

### Texture animations

The PS1 animates textures in two ways, both in the `.blend` files, and in the glTFs with
`--gltf-tex-anims`, as extra animation clips that drive `KHR_texture_transform` offsets
through `KHR_animation_pointer` (both listed in `extensionsUsed` only, so viewers that
don't know them still load the model, at rest):

- repainting part of a texture in VRAM (blinking eyes, mouths, flickering lights,
  beaches): every frame is stacked under the texture in a `<name>_texNN_anim.png`
  (the top one is the texture as it is at rest, which is all the UVs show without the
  extensions) and the clip shifts the material's UVs down to the frame to show;
- moving UVs (lava, water): the faces involved get a material of their own (`_animN`)
  whose UVs the clip shifts across the frames laid out in the texture.

Clips:

- battle models (monsters, party): `eye_blink` (the idle blink; the real one comes every
  15-59 ticks) and `texture_NN` for the other entries of their dynamic texture section
  (section 4; format from HobbitDur's FF8 Ultimate Editor), each stepping through its
  pictures on its own (in-game the animation sequences trigger them);
- field models: `eye_blink` (their model's texture animation: the closed eyes, then the
  open ones), every 2 s;
- stages: `texture_NN`. Their animations are code in the stage files, not data, so the
  list is OpenVIII's (worked out by watching the game) in `stage.STAGE_ANIMS`: stages 8,
  20, 30, 31, 48, 51, 52, 79, 107, 108, 136, 147;
- world map: `water`, every animated water/beach texture (wmset sections 17 and 41: beach
  pictures and water palettes) over one cycle of them all (6 s), each texture area on a
  material of its own (`_cellN`).

DAE and OBJ have no texture animations, nor the glTFs without `--gltf-tex-anims` (no
`_anim` PNGs, no extensions beyond `KHR_materials_unlit`). `--no-tex-anims` leaves them out
of the `.blend` files too.

### Stage notes

- Each stage polygon has a colour the PS1 multiplies its texture by (128 = unchanged):
  baked lighting, darker in the distance or in shadow, brighter in light. It is in the
  glTF/DAE as vertex colours (`COLOR_0`) and in the OBJ as `v x y z r g b`; Blender's
  glTF importer applies them. A quarter of all stage polygons are brighter than 128 (up
  to 255, twice as bright), which glTF can't store (values above 1.0 fail validation),
  so `COLOR_0` is capped at 1.0 and a second set, `COLOR_1`, has the colours at half
  scale, uncapped: texture x `COLOR_1` x 2 is what the PS1 shows. In Blender, run
  `tools/blender_psx_colors.py` after importing a stage to rewire its materials that way.
- Polygons lying on top of others in the same plane (floor patches, decals) are lifted
  ~4 mm so they don't z-fight; the PS1 relied on its drawing order instead.

### World map notes

- Scale: one 2048-unit terrain block = 1 m, so the whole map is 128 m x 96 m; the
  objects use the same scale (Balamb Garden is ~0.6 m across). The world map's own
  scale has nothing to do with the battle/field ones.
- The terrain carries the game's own normals (it is lit in-game; unlit materials, like
  everything else, show the textures as they are).
- Water and beaches are animated (see Texture animations).
- `wmy.obj`, next to `wmx.obj` on the disc, holds the same segments in another order
  (every one of its segments is a copy of one of wmx's), so it isn't ripped.

## Dumps and sample zips (for development)

`--dump KINDS` writes things other than models, each into `<out>/_dump/<kind>/`, and stops:
`files` copies every file of each disc image out of it; `sample` makes the sample zips:

```
python ff8rip.py "FF8 (Disc 1).cue" --dump sample
```

writes `_dump/sample/ff8sample_disc1.zip` (~30 MB): the disc's file tables, the first bytes of every
file, every battle model, a spread of stages and field maps. ff8rip accepts it as input
like a disc, which is how it was developed and tested without uploading whole discs.

`--with` adds specific things to the sample, comma-separated:

```
python ff8rip.py "FF8 (Disc 1).cue" --dump sample --with model_2dc674,model_7ed64f,summons,world
```

- an output folder name from the Field category (`model_2dc674`, `Squall`...): the
  field archives that model comes from (for reporting a broken model);
- `summons`: every magic overlay that holds a summoned creature;
- `world`: the whole world map terrain (adds ~30 MB of game data).

## How it works

- `ff8img.py`: reads FF8DISCn.IMG straight from the disc image. The PS1 version has no
  file names: it finds files through the game's own tables (root table at the start of
  the IMG, battle table in BATTLE.OVL, field table in FIELD.OVL, world map table in
  WORLD.OVL).
- `battle.py`: battle `.dat` files (monsters, party bodies, weapons): skeleton,
  geometry, bit-packed animations, TIM textures; textures are cut out of a virtual VRAM
  through each face's own texture page and palette.
- `field.py`: field character models (main_chr `.mch` files and the field maps'
  character archives).
- `stage.py`: battle stages.
- `layout.py`: the hand-sorted folder of each model (`{category: {file name: folder}}`):
  bosses with their parts in subfolders (`BOSS/NORG/Left_Orb`), stages by place
  (`BG_BATTLE/Dollet_Bridge/a0stg001.gltf`), the GFs' battle models with the summons…
  Models it doesn't list get a folder by the rules below.
- `battleseq.py`: battle animation sequences, read to name the clips.
- `bone_names.json`: bone names for the monsters, party bodies and weapons (`Head`,
  `L_arm_1`…; from HobbitDur's FF8 Ultimate Editor, GPL-3). Bones without a name there
  are `bone_NN`; a party member's weapon bones are `Weapon_…`.
- `fieldscript.py`: field map scripts and dialogue, read to name the NPCs.
- `world.py`: world map terrain (`wmx.obj`, textures in `texl.obj` and `wmset.obj`) and
  the objects/vehicles of `wmset.obj`, after OpenVIII's world map module.
- `export.py`: the model the builders fill in, and its conversion to the riplib model
  (`riplib/model.py`), which `riplib/export.py` writes as glTF / COLLADA / OBJ / PNG.
- `names.py`, `ff8text.py`: names of party models, weapons and battle stages (the latter
  from OpenVIII's stage list); FF8's text encoding.
- `riplib/`: code shared by every *rip script (FF8rip, FF9rip, FFTrip, CvSotNrip, MGSrip,
  MPHDSrip, SotCrip, SC2rip; the same files in each): `discimage.py` + `ecm.py` read disc
  images (`.cue`/`.bin`/`.iso`/`.bin.ecm`), `ndsrom.py` DS ROMs; `model.py` is the model every ripper builds before writing files (nodes, meshes, skins, materials, animations), which `export.py` writes as glTF, GLB, COLLADA and OBJ.
- `tools/render.py`: a small software renderer to check output without a 3D application.
- `tools/blender_psx_colors.py`: Blender helper for stage colours (see above).

Thanks to the FF8 modding community whose research this builds on: the Qhimm wiki and
FF8 Modding Wiki, OpenVIII, Deling (myst6re), the ff8_mch Blender add-on, and the FF8
decompilation project.
