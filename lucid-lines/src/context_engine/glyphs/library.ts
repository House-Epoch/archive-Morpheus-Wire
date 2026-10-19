/**
 * Glyphic Breadcrumb RAG — Preset Glyph Library
 *
 * A standing library of predefined glyph ownership chains for visual primitives.
 * This is the stable scaffold — new data maps onto existing glyphs, not the
 * other way around.
 *
 * Structure:
 *   DOMAIN -> CATEGORY -> FIELD -> VALUES
 *   Each has a permanent glyph assignment.
 *
 * New content (characters, scenes) are assembled by referencing library glyphs.
 * The library IS the type system. Content is instances.
 */

import { writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { GlyphGraph } from './schema.js';

// ── Types ──────────────────────────────────────────────────────────────

/** A single glyph value definition: [label, description]. */
export type GlyphValue = [string, string];

/** Map of glyph ID to value tuple. */
export type GlyphValueMap = Record<string, GlyphValue>;

/** A category within a domain. */
export interface GlyphCategory {
  _glyph: string;
  _label?: string;
  values: GlyphValueMap;
}

/** A top-level domain in the library. */
export interface GlyphDomain {
  _glyph: string;
  _label: string;
  _desc: string;
  values?: GlyphValueMap;
  categories?: Record<string, GlyphCategory>;
}

// ═══════════════════════════════════════════════════════════════════════
// MEDIA TYPE PRESET — quality anchor prepended to all prompts
// ═══════════════════════════════════════════════════════════════════════

export const MEDIA_PRESET =
  '8k cinematic clarity, professional controlled lighting, masterpiece, photorealistic detail';

export const PROMPT_SUFFIX =
  '\n--no text, no watermark, no glyph symbols, no legend overlay, no letters, no words, no writing visible in image';

// ═══════════════════════════════════════════════════════════════════════
// GLYPH LIBRARY — Permanent assignments, never change
// ═══════════════════════════════════════════════════════════════════════

export const LIBRARY: Record<string, GlyphDomain> = {

  // ── COLOR ──────────────────────────────────────────────────────
  color: {
    _glyph: '◈C',
    _label: 'Color',
    _desc: 'color domain',
    values: {
      '◈Crd': ['red', 'pure red, crimson'],
      '◈Cor': ['orange', 'warm orange, amber tones'],
      '◈Cyl': ['yellow', 'bright yellow, gold'],
      '◈Cgn': ['green', 'natural green, emerald'],
      '◈Cbl': ['blue', 'sky blue, cobalt'],
      '◈Cpr': ['purple', 'deep purple, violet'],
      '◈Cpk': ['pink', 'soft pink, rose'],
      '◈Cwh': ['white', 'pure white, ivory, silver'],
      '◈Cbk': ['black', 'jet black, onyx, obsidian'],
      '◈Cbr': ['brown', 'earth brown, chestnut'],
      '◈Cgy': ['grey', 'neutral grey, ash, slate'],
      '◈Cau': ['auburn', 'reddish brown, copper'],
      '◈Ctn': ['tan', 'warm beige, sand, wheat'],
      '◈Ccr': ['cream', 'off-white, ivory, pearl'],
    },
  },

  // ── MATERIAL / TEXTURE ─────────────────────────────────────────
  material: {
    _glyph: '◈M',
    _label: 'Material',
    _desc: 'material and texture domain',
    values: {
      '◈Mlt': ['leather', 'tanned animal hide, supple or worn'],
      '◈Msk': ['silk', 'smooth woven fabric, luminous sheen'],
      '◈Mln': ['linen', 'woven plant fiber, breathable, natural drape'],
      '◈Mwl': ['wool', 'dense knit fiber, warm, textured'],
      '◈Mct': ['cotton', 'soft woven fabric, matte finish'],
      '◈Mmt': ['metal', 'forged metal, polished or weathered'],
      '◈Mst': ['stone', 'carved or natural rock, rough or smooth'],
      '◈Mwd': ['wood', 'grain visible, carved or raw timber'],
      '◈Mgl': ['glass', 'transparent or frosted, reflective'],
      '◈Mfr': ['fur', 'animal pelt, dense soft texture'],
      '◈Mcl': ['clay', 'molded earth, terracotta, ceramic'],
      '◈Mvl': ['velvet', 'dense pile fabric, rich luster'],
    },
  },

  // ── COMPOSITION ────────────────────────────────────────────────
  composition: {
    _glyph: '◈K',
    _label: 'Composition',
    _desc: 'framing, camera, spatial arrangement',
    categories: {
      shot: {
        _glyph: '◈Ks',
        _label: 'Shot Type',
        values: {
          '◈KsWS': ['wide shot', 'full environment, subject small in frame'],
          '◈KsFS': ['full shot', 'subject head to toe, environment visible'],
          '◈KsMS': ['medium shot', 'waist up, conversational framing'],
          '◈KsMC': ['medium close-up', 'chest up, detail + context'],
          '◈KsCU': ['close-up', 'face fills frame, detailed'],
          '◈KsEC': ['extreme close-up', 'single feature, eye or hand'],
          '◈KsOS': ['over-the-shoulder', 'framed past another subject'],
          '◈KsPV': ['POV', 'first person perspective'],
        },
      },
      angle: {
        _glyph: '◈Ka',
        _label: 'Camera Angle',
        values: {
          '◈KaEL': ['eye level', 'neutral, straight on'],
          '◈KaLA': ['low angle', 'looking up, power, authority'],
          '◈KaHA': ['high angle', 'looking down, vulnerability'],
          '◈KaDA': ['dutch angle', 'tilted frame, tension, unease'],
          '◈KaBE': ["bird's eye", 'directly overhead, god view'],
          '◈KaWM': ["worm's eye", 'ground level looking up'],
        },
      },
      depth: {
        _glyph: '◈Kd',
        _label: 'Depth Layer',
        values: {
          '◈KdFG': ['foreground', 'nearest plane, often soft focus'],
          '◈KdMG': ['midground', 'primary action, sharpest focus'],
          '◈KdBG': ['background', 'environment, soft focus, context'],
        },
      },
      placement: {
        _glyph: '◈Kp',
        _label: 'Placement',
        values: {
          '◈KpCn': ['center', 'subject dead center, symmetrical frame'],
          '◈KpLt': ['left third', 'subject on left vertical third'],
          '◈KpRt': ['right third', 'subject on right vertical third'],
          '◈KpTp': ['top frame', 'subject high in frame, ground below'],
          '◈KpBt': ['bottom frame', 'subject low, sky or space above'],
          '◈KpFl': ['frame left edge', 'subject cropped at left edge'],
          '◈KpFr': ['frame right edge', 'subject cropped at right edge'],
          '◈KpOc': ['off-center', 'deliberately asymmetric, weighted frame'],
          '◈KpNs': ['negative space', 'subject small, vast empty surrounds'],
          '◈KpFf': ['frame fill', 'subject fills entire frame edge to edge'],
        },
      },
      grouping: {
        _glyph: '◈Kg',
        _label: 'Grouping',
        values: {
          '◈KgSd': ['side by side', 'subjects shoulder to shoulder, equal'],
          '◈KgSt': ['staggered', 'subjects offset diagonally in depth'],
          '◈KgTr': ['triangle', 'three subjects in triangular arrangement'],
          '◈KgLn': ['line', 'subjects in a row, lateral spread'],
          '◈KgCr': ['circle', 'subjects arranged in ring formation'],
          '◈KgSc': ['scattered', 'subjects placed irregularly through frame'],
          '◈KgLy': ['layered', 'subjects stacked in depth, near to far'],
          '◈KgFb': ['foreground-background split', 'one near, one far, depth gap'],
          '◈KgMr': ['mirrored', 'subjects in symmetrical opposing positions'],
          '◈KgCv': ['converging', 'subjects angled inward toward each other'],
        },
      },
      focus: {
        _glyph: '◈Kf',
        _label: 'Focus',
        values: {
          '◈KfDp': ['deep focus', 'everything sharp, near to far'],
          '◈KfSh': ['shallow focus', 'razor-thin focal plane, heavy bokeh'],
          '◈KfRk': ['rack focus', 'shifting focus from one subject to another'],
          '◈KfSf': ['soft focus', 'gentle diffusion, dreamy overall haze'],
          '◈KfSp': ['split diopter', 'two depth planes sharp simultaneously'],
          '◈KfTl': ['tilt-shift', 'selective focus band, miniature effect'],
          '◈KfBk': ['bokeh', 'out-of-focus highlights, circular light orbs'],
          '◈KfPf': ['pull focus', 'focus drifts forward toward camera'],
        },
      },
      movement: {
        _glyph: '◈Km',
        _label: 'Movement',
        values: {
          '◈KmSt': ['static', 'locked camera, no motion, tableau'],
          '◈KmPn': ['pan', 'horizontal sweep left or right'],
          '◈KmTt': ['tilt', 'vertical sweep up or down'],
          '◈KmDl': ['dolly in', 'camera glides toward subject'],
          '◈KmDo': ['dolly out', 'camera pulls away from subject'],
          '◈KmTk': ['tracking', 'camera moves parallel with subject'],
          '◈KmCr': ['crane', 'sweeping vertical arc, rising or falling'],
          '◈KmSd': ['steadicam', 'fluid floating follow, smooth glide'],
          '◈KmHh': ['handheld', 'raw shake, documentary energy'],
          '◈KmOr': ['orbit', 'camera circles around subject'],
          '◈KmZi': ['zoom in', 'lens zoom compresses toward subject'],
          '◈KmZo': ['zoom out', 'lens zoom reveals wider context'],
        },
      },
      rule: {
        _glyph: '◈Kr',
        _label: 'Comp Rule',
        values: {
          '◈KrTo': ['rule of thirds', 'key elements on third-line intersections'],
          '◈KrSm': ['symmetry', 'mirror balance, centered axis'],
          '◈KrLd': ['leading lines', 'converging lines pull eye to subject'],
          '◈KrFm': ['frame within frame', 'doorway, window, arch as inner frame'],
          '◈KrGr': ['golden ratio', 'spiral placement, natural proportion'],
          '◈KrDg': ['diagonal', 'dynamic tension along diagonal axis'],
          '◈KrFp': ['fill pattern', 'repeating elements, texture density'],
          '◈KrNg': ['negative space rule', 'emptiness as compositional weight'],
          '◈KrCt': ['contrast', 'opposing elements create visual tension'],
          '◈KrOl': ['overlap', 'layered elements imply depth, connection'],
        },
      },
      blocking: {
        _glyph: '◈Kb',
        _label: 'Blocking',
        values: {
          '◈KbFc': ['facing', 'subjects face each other, confrontation'],
          '◈KbAw': ['away', 'subjects face away, separation, departure'],
          '◈KbPl': ['parallel', 'subjects face same direction, aligned'],
          '◈KbVs': ['v-staging', 'two subjects angle toward camera, open V'],
          '◈KbDm': ['dominant', 'one subject elevated or forward, leads scene'],
          '◈KbSb': ['subordinate', 'one subject smaller, behind, diminished'],
          '◈KbCd': ['crowd', 'dense mass of figures, collective presence'],
          '◈KbIs': ['isolated', 'single subject alone, separated from group'],
          '◈KbPx': ['proxemic close', "intimate distance, within arm's reach"],
          '◈KbPd': ['proxemic distant', 'social distance, formal separation'],
        },
      },
      transition: {
        _glyph: '◈Kt',
        _label: 'Transition',
        values: {
          '◈KtCt': ['cut', 'hard immediate switch between shots'],
          '◈KtDs': ['dissolve', 'gradual blend from one image to next'],
          '◈KtFi': ['fade in', 'emerging from solid color into scene'],
          '◈KtFo': ['fade out', 'scene dissolves into solid color'],
          '◈KtWp': ['wipe', 'new image sweeps across replacing old'],
          '◈KtMs': ['match cut', 'shape or motion carries across edit'],
          '◈KtJc': ['jump cut', 'jarring skip forward in same angle'],
          '◈KtSm': ['smash cut', 'abrupt tonal shift between scenes'],
          '◈KtLc': ['L-cut', 'audio leads before visual transition'],
          '◈KtIc': ['iris close', 'circular vignette closes to point'],
        },
      },
      lens: {
        _glyph: '◈Kl',
        _label: 'Lens',
        values: {
          '◈KlWa': ['wide angle', 'broad field, barrel distortion at edges'],
          '◈KlUw': ['ultra wide', 'extreme breadth, heavy perspective warp'],
          '◈KlNm': ['normal', '50mm equivalent, natural human perspective'],
          '◈KlTp': ['telephoto', 'compressed depth, flattened planes'],
          '◈KlMc': ['macro', 'extreme close, tiny details fill frame'],
          '◈KlFe': ['fisheye', '180-degree spherical distortion, curved'],
          '◈KlAn': ['anamorphic', 'oval bokeh, horizontal flare streaks'],
          '◈KlVt': ['vintage', 'soft edges, warm aberration, old glass feel'],
          '◈KlPh': ['pinhole', 'infinite depth, soft overall, no lens blur'],
          '◈KlFr': ['freeform', 'lensbaby effect, selective sweet spot'],
        },
      },
    },
  },

  // ── LIGHTING ───────────────────────────────────────────────────
  lighting: {
    _glyph: '◈L',
    _label: 'Lighting',
    _desc: 'light source, direction, quality',
    categories: {
      direction: {
        _glyph: '◈Ld',
        values: {
          '◈LdF':  ['front', 'flat, even illumination'],
          '◈LdS':  ['side', 'sculpting, half-shadow'],
          '◈LdB':  ['back', 'silhouette, rim light, halo'],
          '◈LdT':  ['top', 'overhead, dramatic shadows below features'],
          '◈LdU':  ['under', 'uplight, eerie, unnatural'],
        },
      },
      quality: {
        _glyph: '◈Lq',
        values: {
          '◈LqH':  ['hard', 'sharp shadows, high contrast, direct source'],
          '◈LqS':  ['soft', 'diffused, gentle gradients, overcast'],
          '◈LqAm': ['ambient', 'no visible source, even fill'],
        },
      },
      temperature: {
        _glyph: '◈Lt',
        values: {
          '◈LtW':  ['warm', 'golden, amber, candlelight 2700-3500K'],
          '◈LtN':  ['neutral', 'balanced daylight 5000-5500K'],
          '◈LtC':  ['cool', 'blue, overcast, moonlight 6500K+'],
        },
      },
    },
  },

  // ── BODY ───────────────────────────────────────────────────────
  body: {
    _glyph: '◈B',
    _label: 'Body',
    _desc: 'physical form, build, features',
    categories: {
      build: {
        _glyph: '◈Bb',
        values: {
          '◈BbSl': ['slender', 'lean, narrow frame'],
          '◈BbAt': ['athletic', 'toned, muscular definition'],
          '◈BbAv': ['average', 'moderate build, unremarkable'],
          '◈BbHv': ['heavy', 'broad, stocky, imposing mass'],
          '◈BbPt': ['petite', 'small frame, delicate'],
          '◈BbTl': ['tall', 'elongated, towering'],
        },
      },
      skin: {
        _glyph: '◈Bs',
        values: {
          '◈BsPl': ['pale', 'porcelain, fair, translucent'],
          '◈BsLt': ['light', 'light complexion, warm undertone'],
          '◈BsMd': ['medium', 'olive, tan, golden'],
          '◈BsDk': ['dark', 'deep brown, rich melanin'],
          '◈BsWt': ['weathered', 'sun-worn, rough, lined'],
        },
      },
      posture: {
        _glyph: '◈Bp',
        values: {
          '◈BpUp': ['upright', 'straight, confident, tall'],
          '◈BpRx': ['relaxed', 'casual, loose, at ease'],
          '◈BpTn': ['tense', 'rigid, coiled, alert'],
          '◈BpHn': ['hunched', 'shoulders forward, guarded'],
          '◈BpLn': ['leaning', 'tilted, weighted to one side'],
        },
      },
    },
  },

  // ── HAIR ───────────────────────────────────────────────────────
  hair: {
    _glyph: '◈H',
    _label: 'Hair',
    _desc: 'head hair properties',
    categories: {
      length: {
        _glyph: '◈Hl',
        values: {
          '◈HlBz': ['buzz', 'shaved or near-shaved'],
          '◈HlSh': ['short', 'above ears, cropped'],
          '◈HlMd': ['medium', 'shoulder length'],
          '◈HlLg': ['long', 'past shoulders, flowing'],
          '◈HlXL': ['very long', 'waist length or beyond'],
        },
      },
      style: {
        _glyph: '◈Hs',
        values: {
          '◈HsSt': ['straight', 'flat, no curl, sleek'],
          '◈HsWv': ['wavy', 'loose S-curves, tousled'],
          '◈HsCr': ['curly', 'tight curls, springy volume'],
          '◈HsBr': ['braided', 'woven strands, plaited'],
          '◈HsBn': ['bun', 'pulled up, knotted'],
          '◈HsFl': ['flowing', 'loose, windswept, natural fall'],
        },
      },
    },
  },

  // ── CLOTHING ───────────────────────────────────────────────────
  clothing: {
    _glyph: '◈CL',
    _label: 'Clothing',
    _desc: 'garment types, fit, layers',
    categories: {
      upper: {
        _glyph: '◈CLu',
        values: {
          '◈CLuSh': ['shirt', 'collared or collarless top'],
          '◈CLuBl': ['blouse', 'loose draped top'],
          '◈CLuVs': ['vest', 'sleeveless layering piece'],
          '◈CLuJk': ['jacket', 'structured outer layer'],
          '◈CLuCk': ['cloak', 'full drape, hooded or open'],
          '◈CLuAr': ['armor', 'protective plating or chainmail'],
          '◈CLuRb': ['robe', 'full length draped garment'],
          '◈CLuTn': ['tunic', 'knee-length loose top'],
        },
      },
      lower: {
        _glyph: '◈CLl',
        values: {
          '◈CLlPn': ['pants', 'full leg covering'],
          '◈CLlSk': ['skirt', 'waist-down drape'],
          '◈CLlSr': ['shorts', 'above knee leg covering'],
          '◈CLlLg': ['leggings', 'fitted leg covering'],
        },
      },
      feet: {
        _glyph: '◈CLf',
        values: {
          '◈CLfBt': ['boots', 'ankle or knee-high, sturdy'],
          '◈CLfSh': ['shoes', 'standard footwear'],
          '◈CLfSn': ['sandals', 'open, strapped'],
          '◈CLfBr': ['barefoot', 'no footwear'],
        },
      },
      interior_garment: {
        _glyph: '◈CLi',
        values: {
          '◈CLiUs': ['undershirt', 'base layer top, fitted or loose'],
          '◈CLiCm': ['camisole', 'lightweight layering piece, thin straps'],
          '◈CLiSl': ['slip', 'smooth interior lining garment'],
          '◈CLiTh': ['thermal', 'insulating base layer, full coverage'],
          '◈CLiWr': ['wrap', 'tied interior garment, structured or flowing'],
        },
      },
      style: {
        _glyph: '◈CLs',
        _label: 'Style',
        values: {
          '◈CLsFm': ['formal', 'tailored, pressed, occasion-ready'],
          '◈CLsCa': ['casual', 'relaxed everyday wear, comfortable'],
          '◈CLsSw': ['streetwear', 'urban, graphic, sneaker culture'],
          '◈CLsVn': ['vintage', 'retro era styling, period-accurate'],
          '◈CLsMl': ['military', 'structured, olive drab, epaulettes, utility'],
          '◈CLsBo': ['bohemian', 'layered, flowing, earthy, eclectic'],
          '◈CLsPk': ['punk', 'ripped, patched, studded, rebellious'],
          '◈CLsHc': ['haute_couture', 'avant-garde, editorial, runway-level'],
          '◈CLsTr': ['tribal', 'indigenous patterns, natural dyes, handcrafted'],
          '◈CLsMn': ['minimalist', 'clean lines, neutral tones, understated'],
          '◈CLsGo': ['gothic', 'dark, ornate, Victorian-inspired, dramatic'],
          '◈CLsRo': ['romantic', 'soft, ruffled, lace-trimmed, feminine'],
          '◈CLsPr': ['preppy', 'collared, clean-cut, ivy league aesthetic'],
          '◈CLsAt': ['athletic', 'performance wear, moisture-wicking, sporty'],
          '◈CLsWs': ['western', 'denim, fringe, cowboy influence, rugged'],
        },
      },
      fit: {
        _glyph: '◈CLx',
        _label: 'Fit',
        values: {
          '◈CLxTl': ['tailored', 'precision cut, body-conforming seams'],
          '◈CLxOs': ['oversized', 'deliberately loose, volume-forward'],
          '◈CLxFt': ['fitted', 'close to body, defining silhouette'],
          '◈CLxDr': ['draped', 'fabric falling in natural folds, gravity-led'],
          '◈CLxLy': ['layered', 'multiple visible garments stacked'],
          '◈CLxDs': ['distressed', 'worn, faded, torn, lived-in texture'],
          '◈CLxFl': ['flowing', 'lightweight, movement-catching, billowing'],
          '◈CLxSt': ['structured', 'rigid shape, architectural, holds form'],
          '◈CLxCr': ['cropped', 'shortened hemline, midriff or ankle visible'],
          '◈CLxAs': ['asymmetric', 'uneven hem or neckline, avant-garde cut'],
        },
      },
      outfit: {
        _glyph: '◈CLo',
        _label: 'Outfit',
        values: {
          '◈CLoSu': ['suit', 'matching jacket and trousers, professional'],
          '◈CLoGw': ['gown', 'full-length formal dress, floor-sweeping'],
          '◈CLoTc': ['tactical', 'utility pockets, reinforced, field-ready'],
          '◈CLoUn': ['uniform', 'standardized institutional attire'],
          '◈CLoWd': ['wedding', 'ceremonial bridal or groom attire'],
          '◈CLoFv': ['festival', 'colorful, expressive, celebratory layers'],
          '◈CLoRt': ['ritual', 'ceremonial robes, symbolic garments'],
          '◈CLoSp': ['sportswear', 'jersey, tracksuit, performance gear'],
          '◈CLoWk': ['workwear', 'durable, functional, trade-specific'],
          '◈CLoSl': ['sleepwear', 'soft, loose, nighttime comfort'],
          '◈CLoSm': ['swimwear', 'water-appropriate, streamlined'],
          '◈CLoAp': ['apron', 'front-covering work garment, pocketed'],
          '◈CLoCt': ['costume', 'theatrical, character-specific, fantastical'],
          '◈CLoRg': ['regalia', 'royal or official ceremonial dress'],
        },
      },
      accessory: {
        _glyph: '◈CLa',
        _label: 'Accessory',
        values: {
          '◈CLaHt': ['hat', 'head covering, brimmed or fitted'],
          '◈CLaSc': ['scarf', 'neck or head wrap, draped fabric'],
          '◈CLaGl': ['gloves', 'hand covering, leather or fabric'],
          '◈CLaBt': ['belt', 'waist cinch, buckled or tied'],
          '◈CLaGs': ['glasses', 'eyewear, corrective or decorative'],
          '◈CLaMk': ['mask', 'face covering, partial or full'],
          '◈CLaJw': ['jewelry', 'rings, necklace, bracelet, earrings'],
          '◈CLaWt': ['watch', 'wrist timepiece, analog or digital'],
          '◈CLaBg': ['bag', 'carried container, satchel, purse, backpack'],
          '◈CLaCp': ['cape', 'shoulder-draped flowing back piece'],
          '◈CLaCn': ['crown', 'headpiece, tiara, circlet, ornamental'],
          '◈CLaVl': ['veil', 'sheer face or head drape'],
          '◈CLaBd': ['bandana', 'folded cloth, head or neck tied'],
          '◈CLaSs': ['sash', 'diagonal or waist-tied ribbon, ceremonial'],
        },
      },
      fabric: {
        _glyph: '◈CLm',
        _label: 'Fabric',
        values: {
          '◈CLmSk': ['silk', 'smooth, lustrous, lightweight sheen'],
          '◈CLmDn': ['denim', 'sturdy cotton twill, indigo or washed'],
          '◈CLmLt': ['leather', 'tanned hide, supple or stiff'],
          '◈CLmLn': ['linen', 'light, breathable, natural crease'],
          '◈CLmLc': ['lace', 'openwork fabric, delicate patterning'],
          '◈CLmWl': ['wool', 'thick, warm, woven or knitted'],
          '◈CLmSt': ['satin', 'glossy smooth surface, formal sheen'],
          '◈CLmMs': ['mesh', 'open-weave, semi-transparent, layering'],
          '◈CLmFr': ['fur_trim', 'soft edge lining, natural or faux'],
          '◈CLmSq': ['sequined', 'reflective discs, sparkle, festive'],
          '◈CLmTw': ['tweed', 'rough textured weave, heritage feel'],
          '◈CLmVl': ['velvet', 'dense soft pile, rich depth'],
          '◈CLmCt': ['cotton', 'soft, breathable, everyday comfort'],
          '◈CLmCf': ['chiffon', 'sheer, lightweight, floating layers'],
        },
      },
    },
  },

  // ── ACTION / POSE ──────────────────────────────────────────────
  action: {
    _glyph: '◈A',
    _label: 'Action',
    _desc: 'what the subject is doing',
    values: {
      '◈Ast': ['standing', 'upright, stationary, weight balanced'],
      '◈Awk': ['walking', 'mid-stride, one foot forward'],
      '◈Arn': ['running', 'full stride, dynamic motion'],
      '◈Asn': ['sitting', 'seated, weight on surface'],
      '◈Akn': ['kneeling', 'one or both knees down'],
      '◈Alr': ['looking right', 'head turned, gaze directed right'],
      '◈All': ['looking left', 'head turned, gaze directed left'],
      '◈Ala': ['looking away', 'turned from camera, back visible'],
      '◈Alc': ['looking at camera', 'direct gaze, eye contact'],
      '◈Ahr': ['holding right', 'object in right hand'],
      '◈Ahl': ['holding left', 'object in left hand'],
      '◈Ars': ['arms crossed', 'defensive, contemplative'],
      '◈Arg': ['reaching', 'arm extended, grasping'],
      '◈Aln': ['leaning', 'tilted, weighted to one side'],
    },
  },

  // ── MOOD / ATMOSPHERE ──────────────────────────────────────────
  mood: {
    _glyph: '◈MO',
    _label: 'Mood',
    _desc: 'emotional atmosphere of the scene',
    values: {
      '◈MOcm': ['calm', 'serene, peaceful, still'],
      '◈MOtn': ['tense', 'uneasy, suspenseful, charged'],
      '◈MOml': ['melancholic', 'sad, wistful, heavy'],
      '◈MOjy': ['joyful', 'bright, warm, uplifting'],
      '◈MOdr': ['dramatic', 'high stakes, intense, pivotal'],
      '◈MOms': ['mysterious', 'enigmatic, foggy, uncertain'],
      '◈MOgm': ['grim', 'dark, foreboding, oppressive'],
      '◈MOep': ['epic', 'grand, vast, awe-inspiring'],
    },
  },

  // ── ENVIRONMENT ────────────────────────────────────────────────
  environment: {
    _glyph: '◈E',
    _label: 'Environment',
    _desc: 'setting and surroundings',
    values: {
      '◈Efr': ['forest', 'trees, canopy, undergrowth'],
      '◈Emt': ['mountain', 'peaks, cliffs, altitude'],
      '◈Eoc': ['ocean', 'open water, waves, horizon'],
      '◈Ect': ['city', 'buildings, streets, urban'],
      '◈Eds': ['desert', 'sand, arid, heat haze'],
      '◈Ein': ['interior', 'inside a structure, walls, ceiling'],
      '◈Ecv': ['cave', 'underground, rock walls, dim'],
      '◈Efd': ['field', 'open grassland, rolling terrain'],
      '◈Esw': ['swamp', 'murky water, moss, dense fog'],
      '◈Ern': ['ruins', 'crumbling structures, overgrown stone'],
    },
  },

  // ── SCENE EVENT ───────────────────────────────────────────────
  scene_event: {
    _glyph: '◈SE',
    _label: 'Scene Event',
    _desc: 'narrative action anchoring what the viewer sees',
    categories: {
      event_type: {
        _glyph: '◈SEt',
        _label: 'Event Type',
        values: {
          '◈SEtCn': ['confrontation', 'two parties face off, hostile stance, tension'],
          '◈SEtDs': ['discovery', 'character finds or reveals something hidden'],
          '◈SEtEs': ['escape', 'fleeing danger, urgent motion away from threat'],
          '◈SEtPr': ['pursuit', 'chasing, hunter and prey dynamic'],
          '◈SEtBt': ['betrayal', 'ally turns hostile, shock and deception'],
          '◈SEtRn': ['reunion', 'reuniting after separation, recognition'],
          '◈SEtLs': ['loss', 'grieving, something taken or absent'],
          '◈SEtVc': ['victory', 'triumph, celebration, conquest achieved'],
          '◈SEtSc': ['sacrifice', 'giving up something precious, selfless act'],
          '◈SEtRv': ['revelation', 'truth unveiled, dramatic realization'],
          '◈SEtAr': ['arrival', 'entering a new place, first impression'],
          '◈SEtDp': ['departure', 'leaving, farewell, turning away'],
          '◈SEtBd': ['bonding', 'forming connection, shared moment'],
          '◈SEtDl': ['standoff', 'one-on-one face-off, dramatic tension'],
        },
      },
      intensity: {
        _glyph: '◈SEi',
        _label: 'Intensity',
        values: {
          '◈SEiQu': ['quiet', 'subtle, understated, stillness carries weight'],
          '◈SEiSm': ['simmering', 'building tension, not yet erupted'],
          '◈SEiHt': ['heated', 'active conflict, raised voices or motion'],
          '◈SEiEx': ['peak', 'peak intensity, dramatic crescendo, maximum energy'],
          '◈SEiAf': ['aftermath', 'calm after storm, settling dust, exhaustion'],
        },
      },
    },
  },

  // ── SPATIAL & FOCAL ──────────────────────────────────────────────
  spatial: {
    _glyph: '◈SP',
    _label: 'Spatial',
    _desc: 'subject arrangement and focal anchors',
    categories: {
      position: {
        _glyph: '◈SPp',
        _label: 'Position',
        values: {
          '◈SPpFc': ['facing', 'subjects face each other, eye line connected'],
          '◈SPpBb': ['back_to_back', 'turned away from each other, spines close'],
          '◈SPpSr': ['surrounded', 'one enclosed by many, ring formation'],
          '◈SPpIs': ['isolated', 'alone in open space, no one nearby'],
          '◈SPpEl': ['elevated', 'subject raised above others, stairs or ledge'],
          '◈SPpBl': ['below', 'subject lower than others, looking up'],
          '◈SPpLd': ['leading', 'walking ahead, others follow behind'],
          '◈SPpCr': ['cornered', 'backed against wall or edge, no retreat'],
        },
      },
      focal_anchor: {
        _glyph: '◈SPf',
        _label: 'Focal Anchor',
        values: {
          '◈SPfWp': ['tool_drawn', 'implement, staff, or tool held prominently'],
          '◈SPfDr': ['door_open', 'threshold visible, passage between spaces'],
          '◈SPfFr': ['fire', 'flames, torch, campfire as light source and focus'],
          '◈SPfOb': ['object_held', 'character gripping something significant'],
          '◈SPfMr': ['mirror', 'reflection visible, doubling or self-regard'],
          '◈SPfLt': ['letter', 'document, scroll, or paper as plot device'],
          '◈SPfBd': ['impact_mark', 'visible mark, scuff, weathered surface detail'],
          '◈SPfSh': ['shadow', 'dramatic shadow cast, ominous silhouette'],
          '◈SPfLk': ['lock', 'door locked, chains, barrier, imprisonment implied'],
          '◈SPfCr': ['crown', 'symbol of authority, throne, scepter, regalia'],
        },
      },
    },
  },

  // ── DYNAMICS & EMOTION ────────────────────────────────────────
  dynamics: {
    _glyph: '◈DY',
    _label: 'Dynamics',
    _desc: 'interpersonal forces and emotional states visible in body language',
    categories: {
      relationship: {
        _glyph: '◈DYr',
        _label: 'Relationship',
        values: {
          '◈DYrTn': ['tension', 'opposing forces, rigid postures, guarded eyes'],
          '◈DYrIn': ['intimacy', 'closeness, soft touch, shared breath'],
          '◈DYrDm': ['dominance', 'one towers or looms, power imbalance visible'],
          '◈DYrSb': ['submission', 'yielding, lowered gaze, smaller posture'],
          '◈DYrAl': ['alliance', 'side by side, matching stance, unified'],
          '◈DYrRv': ['rivalry', 'mirrored stance, competitive sizing up'],
          '◈DYrPr': ['protection', 'shielding another, body between threat and ward'],
          '◈DYrIg': ['ignoring', 'turned away, dismissive posture, no eye contact'],
        },
      },
      emotion: {
        _glyph: '◈DYe',
        _label: 'Emotion',
        values: {
          '◈DYeFr': ['fear', 'wide eyes, drawn back, defensive shrink'],
          '◈DYeAn': ['anger', 'clenched jaw, forward lean, narrowed eyes'],
          '◈DYeSr': ['sorrow', 'downcast eyes, slumped shoulders, tear tracks'],
          '◈DYeJy': ['joy', 'bright eyes, open posture, genuine smile'],
          '◈DYeSk': ['shock', 'frozen, mouth open, hands raised'],
          '◈DYeDt': ['determination', 'set jaw, steady gaze, squared shoulders'],
          '◈DYeDp': ['despair', 'collapsed posture, face in hands, hollow stare'],
          '◈DYeHp': ['hope', 'eyes lifted upward, slight lean forward, softening'],
          '◈DYeCn': ['contempt', 'one-sided smirk, chin raised, looking down'],
          '◈DYeEx': ['exhaustion', 'heavy lids, loose limbs, labored breath visible'],
        },
      },
    },
  },

  // ── NARRATIVE CONTEXT ─────────────────────────────────────────
  narrative: {
    _glyph: '◈NR',
    _label: 'Narrative',
    _desc: 'story structure anchors — era, beat type, scope',
    categories: {
      era: {
        _glyph: '◈NRe',
        _label: 'Era',
        values: {
          '◈NReAn': ['ancient', 'pre-medieval, stone temples, bronze age craftsmanship'],
          '◈NReMd': ['medieval', 'castles, swords, feudal, torchlit'],
          '◈NReRn': ['renaissance', 'ornate architecture, classical art, cultural flourishing'],
          '◈NReIn': ['industrial', 'smokestacks, gears, coal, steam, iron'],
          '◈NReMo': ['modern', 'contemporary urban, cars, glass buildings'],
          '◈NReFu': ['future', 'sci-fi, holographic, sleek, advanced tech'],
          '◈NRePo': ['post_apocalyptic', 'ruins of civilization, overgrown, scavenged'],
        },
      },
      beat_type: {
        _glyph: '◈NRb',
        _label: 'Beat Type',
        values: {
          '◈NRbSt': ['setup', 'establishing normal, before disruption'],
          '◈NRbIn': ['inciting', 'the event that changes everything'],
          '◈NRbRs': ['rising', 'escalating stakes, complications mount'],
          '◈NRbCx': ['climax', 'peak confrontation, maximum stakes'],
          '◈NRbFl': ['falling', 'consequences settling, tension releasing'],
          '◈NRbRe': ['resolution', 'new normal established, closure'],
          '◈NRbTw': ['twist', 'unexpected reversal, subverted expectation'],
        },
      },
      scope: {
        _glyph: '◈NRs',
        _label: 'Scope',
        values: {
          '◈NRsIt': ['close_quarters', 'personal space, nearby, hushed'],
          '◈NRsRm': ['room', 'single interior space, contained'],
          '◈NRsBd': ['building', 'structure and immediate surroundings'],
          '◈NRsSt': ['street', 'urban block, neighborhood scale'],
          '◈NRsVs': ['vista', 'landscape, horizon visible, vast scale'],
          '◈NRsAr': ['aerial', 'gods eye, map-like overview of terrain'],
        },
      },
    },
  },

  // ── VOCAL ─────────────────────────────────────────────────────
  vocal: {
    _glyph: '◈VC',
    _label: 'Vocal',
    _desc: 'voice qualities visible in performance',
    categories: {
      tone: {
        _glyph: '◈VCt',
        _label: 'Tone',
        values: {
          '◈VCtWm': ['warm', 'gentle, comforting, low resonance'],
          '◈VCtCd': ['cold', 'clipped, detached, sharp precision'],
          '◈VCtGr': ['gravelly', 'rough, worn, deep texture'],
          '◈VCtSl': ['silky', 'smooth, measured, persuasive flow'],
          '◈VCtBk': ['broken', 'cracking, emotional strain audible'],
          '◈VCtBm': ['booming', 'loud, commanding, fills the room'],
        },
      },
      pattern: {
        _glyph: '◈VCp',
        _label: 'Pattern',
        values: {
          '◈VCpWh': ['whisper', 'barely audible, hushed, secretive'],
          '◈VCpSh': ['shout', 'raised volume, urgency or anger'],
          '◈VCpMn': ['monotone', 'flat delivery, suppressed emotion'],
          '◈VCpSg': ['singing', 'melodic, rhythmic speech pattern'],
          '◈VCpSt': ['stutter', 'halting, nervous, words catching'],
          '◈VCpDw': ['drawl', 'slow, elongated vowels, unhurried'],
        },
      },
    },
  },

  // ── PROPS ─────────────────────────────────────────────────────
  props: {
    _glyph: '◈PR',
    _label: 'Props',
    _desc: 'physical objects that anchor scenes',
    categories: {
      implement: {
        _glyph: '◈PRw',
        _label: 'Implement',
        values: {
          '◈PRwSd': ['long_blade', 'ornamental steel, hilt and guard visible'],
          '◈PRwDg': ['utility_knife', 'short implement, pocketable, detailed'],
          '◈PRwBw': ['bow', 'curved wood, string drawn or at rest'],
          '◈PRwGn': ['device', 'handheld mechanism, modern or period appropriate'],
          '◈PRwSf': ['staff', 'long wooden pole, walking or ceremonial'],
        },
      },
      tool: {
        _glyph: '◈PRt',
        _label: 'Tool',
        values: {
          '◈PRtLn': ['lantern', 'portable light source, warm glow'],
          '◈PRtKy': ['key', 'metal key, ornate or simple, access implied'],
          '◈PRtMp': ['map', 'unfolded document showing terrain or routes'],
          '◈PRtCp': ['compass', 'navigation device, direction finding'],
          '◈PRtRp': ['rope', 'coiled or taut, binding or climbing'],
        },
      },
      artifact: {
        _glyph: '◈PRa',
        _label: 'Artifact',
        values: {
          '◈PRaRg': ['ring', 'finger ring, possibly enchanted or significant'],
          '◈PRaAm': ['amulet', 'necklace pendant, protective or magical'],
          '◈PRaBk': ['book', 'tome, journal, ancient text'],
          '◈PRaCn': ['coin', 'currency piece, trade or token'],
          '◈PRaOr': ['orb', 'sphere, crystal ball, glowing or dark'],
        },
      },
    },
  },

  // ── TIME ───────────────────────────────────────────────────────
  time: {
    _glyph: '◈T',
    _label: 'Time',
    _desc: 'time of day, season',
    values: {
      '◈Tdn': ['dawn', 'first light, pink horizon, cool air'],
      '◈Tmr': ['morning', 'bright, fresh, long shadows'],
      '◈Tmd': ['midday', 'overhead sun, minimal shadow'],
      '◈Taf': ['afternoon', 'warm golden angle, lengthening shadows'],
      '◈Tsk': ['sunset', 'golden hour, orange sky, long light'],
      '◈Tdk': ['dusk', 'twilight blue, fading light'],
      '◈Tnt': ['night', 'dark, moonlit or starlit'],
      '◈Tst': ['storm', 'overcast, dramatic clouds, rain'],
    },
  },
};


// ═══════════════════════════════════════════════════════════════════════
// Build library graph from LIBRARY constant
// ═══════════════════════════════════════════════════════════════════════

export function buildLibraryGraph(): GlyphGraph {
  const g = new GlyphGraph('glyph_preset_library');

  function addDomain(domainKey: string, domain: GlyphDomain): void {
    const glyph = domain._glyph;
    const label = domain._label;
    const desc = domain._desc ?? label;
    g.addNode(glyph, label, desc, 'domain');

    // Direct values
    if (domain.values) {
      for (const [vg, [vl, vd]] of Object.entries(domain.values)) {
        g.addNode(vg, vl, vd, 'value');
        g.addEdge(glyph, vg, 'has');
      }
    }

    // Nested categories
    if (domain.categories) {
      for (const [catKey, cat] of Object.entries(domain.categories)) {
        const cg = cat._glyph;
        const cl = cat._label ?? catKey;
        g.addNode(cg, cl, cl, 'category');
        g.addEdge(glyph, cg, 'has');

        if (cat.values) {
          for (const [vg, [vl, vd]] of Object.entries(cat.values)) {
            g.addNode(vg, vl, vd, 'value');
            g.addEdge(cg, vg, 'has');
          }
        }
      }
    }
  }

  for (const [dk, dv] of Object.entries(LIBRARY)) {
    addDomain(dk, dv);
  }

  return g;
}

// ═══════════════════════════════════════════════════════════════════════
// Save canonical library artifacts to Core Legend/
// ═══════════════════════════════════════════════════════════════════════

export interface SaveCoreResult {
  libraryB64: string;
  libraryXml: string;
}

/**
 * Build the library graph and save canonical artifacts to Core Legend/.
 *
 * Writes:
 *   Core Legend/library.xml.b64  — compressed XML (source of truth)
 *   Core Legend/library.xml      — raw XML (human-readable)
 *
 * PNG rendering is intentionally omitted (no Pillow equivalent needed).
 */
export function saveCoreLibrary(baseDir?: string): SaveCoreResult {
  const root = baseDir
    ?? join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
  const coreDir = join(root, 'Core Legend');
  mkdirSync(coreDir, { recursive: true });

  // Build graph and compress
  const graph = buildLibraryGraph();
  const compressed = graph.toCompressedXml();

  // Save compressed XML (base64)
  const b64Path = join(coreDir, 'library.xml.b64');
  writeFileSync(b64Path, compressed, 'ascii');

  // Save raw XML (human-readable)
  const rawXml = graph.toXml();
  const xmlPath = join(coreDir, 'library.xml');
  writeFileSync(xmlPath, rawXml, 'utf-8');

  return { libraryB64: b64Path, libraryXml: xmlPath };
}
