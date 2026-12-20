---
name: RepoHunter
description: Check a repo before your AI agent installs it. Reuse, don't reinvent.
colors:
  lime: "#b8ff3c"
  on-lime: "#22252b"
  cyan: "#38bdf8"
  green: "#34d399"
  amber: "#fbbf24"
  red: "#fb7185"
  navy-ground: "#272b32"
  terminal-well: "#1e2127"
  navy-raised: "#2f343c"
  navy-card: "#383e48"
  hairline: "#49515e"
  hairline-strong: "#5f697a"
  text: "#f4f6fa"
  text-soft: "#d8dee9"
  text-muted: "#a9b3c4"
typography:
  display:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "clamp(34px, 4.4vw, 54px)"
    fontWeight: 800
    lineHeight: 1.06
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "clamp(26px, 3vw, 34px)"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "-0.025em"
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.6
  lede:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.55
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "12px"
    fontWeight: 700
    lineHeight: 1.6
    letterSpacing: "0.02em"
  meta:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
  row:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.6
  subtitle:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, sans-serif"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: 1.6
  mono:
    fontFamily: "ui-monospace, \"SF Mono\", SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.6
  verdict:
    fontFamily: "ui-monospace, \"SF Mono\", SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 800
    letterSpacing: "0.02em"
rounded:
  chip: "6px"
  sm: "8px"
  md: "10px"
  lg: "12px"
  xl: "14px"
  panel: "16px"
spacing:
  gutter: "24px"
  gutter-sm: "18px"
  row: "22px"
  column-gap: "56px"
  section: "72px"
  section-sm: "56px"
components:
  button-primary:
    backgroundColor: "{colors.lime}"
    textColor: "{colors.on-lime}"
    rounded: "{rounded.lg}"
    padding: "13px 22px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    rounded: "{rounded.lg}"
    padding: "13px 22px"
  copy-button:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    rounded: "{rounded.sm}"
    padding: "5px 12px"
  copy-button-primary:
    backgroundColor: "{colors.lime}"
    textColor: "{colors.on-lime}"
    rounded: "{rounded.sm}"
    padding: "6px 16px"
  input-repo:
    backgroundColor: "{colors.navy-raised}"
    textColor: "{colors.text}"
    typography: "{typography.mono}"
    rounded: "{rounded.lg}"
    padding: "13px 15px"
  chip-verdict:
    typography: "{typography.verdict}"
    rounded: "{rounded.chip}"
    padding: "2px 9px"
  chip-example:
    backgroundColor: "{colors.navy-raised}"
    textColor: "{colors.text-soft}"
    typography: "{typography.mono}"
    rounded: "{rounded.sm}"
    padding: "7px 11px"
  session-panel:
    backgroundColor: "{colors.terminal-well}"
    textColor: "{colors.text-soft}"
    rounded: "{rounded.panel}"
  tool-call:
    backgroundColor: "{colors.navy-raised}"
    textColor: "{colors.text-soft}"
    typography: "{typography.mono}"
    rounded: "{rounded.md}"
  code-block:
    backgroundColor: "{colors.navy-raised}"
    textColor: "{colors.text}"
    typography: "{typography.mono}"
    rounded: "{rounded.lg}"
    padding: "14px"
  result-tile:
    backgroundColor: "{colors.navy-card}"
    textColor: "{colors.text-soft}"
    rounded: "{rounded.xl}"
    padding: "18px 18px 16px"
  agent-prompt-button:
    backgroundColor: "{colors.navy-raised}"
    textColor: "{colors.cyan}"
    rounded: "{rounded.md}"
    padding: "9px 12px"
---

# Design System: RepoHunter

## Overview

**Creative North Star: "The Moment Before Install"**

RepoHunter's world is a developer's terminal at night: a deep navy ground, hairline-ruled rows, and real tool output set in monospace. The page doesn't sell the product with slogans or gradient heroes. It shows the moment an agent is about to add a dependency and RepoHunter returns a verdict with reasons, so the visual system is built to make machine output legible and believable. Density is moderate. Content sits in one 1140px column, split by 1px hairlines into ledger rows rather than a grid of floating cards.

Color is mostly withheld. Navy and three text tones do almost all the work. Cyan marks anything you can follow or invoke, and the four verdict hues appear only where a verdict or a status fact appears. Lime is the brand's loudest voice and the one most carefully rationed: it fills a GO verdict and one primary action per section, and otherwise appears only as interaction feedback. Honesty is a visual habit here. Every claim or output has a muted caveat sitting next to it, in the same block.

This system was recorded from the shipped homepage (site/index.html, 2026-10-04). The older surfaces (report page, guides) share the navy-and-lime world but predate this system. See the drift notes under Do's and Don'ts.

**Key Characteristics:**
- Navy ground with tonal layering. No shadows.
- Lime is rationed to verdicts, primary actions, interaction state, and the key phrase of a headline (`h1 em`, `h2 em`). A solid lime fill belongs to the primary action alone; the header Install button is a lime outline. Type is Geist and Geist Mono, self-hosted from `site/fonts/`, with the system stack as fallback.
- Agent-session panels with monospace tool calls are the signature component.
- Hairline ledger rows instead of card grids for explanatory content.
- Mono for machine text, system sans for human text.
- A muted limit or provenance line sits beside every claim.

## Colors

A near-black navy field with three cool text tones, one rationed lime voice, cyan for anything you can follow, and a four-color verdict vocabulary.

### Primary
- **Signal Lime** (`lime`): Fills the GO verdict chip, at a 14% tint, and the single primary action in a section: the hero's install Copy, "Check repo", "Book an audit". Also used for interaction feedback: the focus ring, the hover border on ghost and copy buttons, the "copied" state, the text caret and the selection tint. Text on a lime fill is always **Ink on Lime** (`on-lime`), never white.

### Secondary
- **Tool Cyan** (`cyan`): Links, tool-call signatures (`repohunter.evaluate_repo(...)`), the per-tile "Copy prompt for your agent" button, badge markdown and the loading state. Cyan means "this is invokable or followable." It is the secondary accent and carries more of the page than lime does.

### Tertiary (verdict and status)
- **Verdict Amber** (`amber`): MAYBE chips.
- **Verdict Rose** (`red`): SKIP chips and negative status facts ("archived", "NOASSERTION").
- **Verdict Green** (`green`): CLEAN safety chips and positive status facts ("maintained", "MIT").
Chips use the hue as text on a 14 to 15% tint of the same hue. Status facts outside chips use the hue as plain text.

### Neutral
- **Navy Ground** (`navy-ground`): Page background.
- **Terminal Well** (`terminal-well`): The agent-session panel. It sits a step *darker* than the ground, so it reads as a recessed screen.
- **Raised Navy** (`navy-raised`): Code blocks, tool-call frames, inputs, the install block, example chips.
- **Card Navy** (`navy-card`): Live result tiles in the try-it section, the only true cards.
- **Hairline** (`hairline`): Every 1px divider, section rule and container border.
- **Strong Hairline** (`hairline-strong`): Borders on interactive controls (inputs, ghost and copy buttons) and the scrollbar thumb.
- **Text** (`text`): Headings, emphasized terms, user turns, code inside prose.
- **Soft Text** (`text-soft`): Body copy, ledes, agent turns, nav links.
- **Muted Text** (`text-muted`): Labels, keys in key/value output, limits, provenance, footer.

### Named Rules
**The Rationed Lime Rule.** At rest, lime fills only a GO verdict and at most one primary action per section. Everywhere else lime is a response to the user: focus, hover border, copied state, caret, selection. A second lime fill in the same section's UI is a defect. The rule governs page UI only: the dragonfly logo's lime-to-cyan artwork and the product's rendered output images (the README badge and report card shown in the badge section) carry their own lime and gradients.

**The Verdict Vocabulary Rule.** Lime, amber, rose and green mean GO, MAYBE, SKIP and CLEAN or positive. Never use them decoratively. A rose or green word on this site is always a status fact.

## Typography

**Display Font:** System sans (-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif). *Open decision.*
**Body Font:** The same system sans stack.
**Label/Mono Font:** ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, monospace.

**Character:** Heavy, tightly tracked sans headings over a plain reading face, set beside a terminal mono that carries every piece of machine output. The voice is the user's own toolchain.

**Open decision: display face.** The build ships the system stack for both display and body. The owner has not decided whether to self-host a display face. Treat the system stack as current, not as a settled brand choice. Don't introduce a face, and don't write rules that depend on the system face's specific look, until the owner decides.

### Hierarchy
- **Display** (`display`): The one h1. Uses `text-wrap: balance`, and emphasis is italic in the same color.
- **Headline** (`headline`): Section h2s. Balanced wrap.
- **Title** (`title`): Row heads in the ledger (check names, install ways). In the result tiles the title switches to mono 17px/700, because a repo name is machine text.
- **Lede** (`lede`): The hero definition, max 46ch. Section subtitles run at 17px (`subtitle`) in Soft Text, max 62ch.
- **Body** (`body`): Running copy at 15px (`row`) in Soft Text; secondary text and metadata at 14px (`meta`), with emphasis in Text weight 700.
- **Label** (`label`): Speaker labels ("You", "Agent") in the session panel, sentence case, Muted Text.
- **Mono** (`mono`): Tool calls, key/value output, code blocks (13 to 14px), repo inputs (14 to 15px), example chips.
- **Verdict** (`verdict`): The chip word only.

### Named Rules
**The Machine Text Rule.** Displayed machine output and machine input are set in mono: verdict chips, tool calls, key/value output, scores, code blocks, repo inputs and inline code. A verdict name or URL mentioned inside a human sentence stays in the sans; human sentences are never set in mono.

**The Sentence-Case Label Rule.** Labels are short, sentence case and muted ("You", "verdict", "In Claude Code"). The shipped homepage has no uppercase tracked labels.

## Layout

A single centered column (max 1140px, 24px gutter, 18px under 560px). The hero is a two-column grid weighted toward the evidence (5fr copy : 6fr session panel, 56px gap), with 64px above and 72px below. Sections are separated by a full-width hairline and 72px of vertical padding (56px on small screens). Explanatory content uses two-column ledgers (checks, teams, badge) with a 56px column gap, or label-plus-content rows (install ways at 4fr : 7fr). Rows are 22 to 24px tall, each with its own top hairline. Result tiles are the only auto-fill grid (min 300px, 16px gap). The FAQ flows as two text columns (min 340px).

Responsive behavior: at 920px every two-column layout collapses to one, and the session log drops its reserved height. At 560px the nav hides the Install link, the try-it input stacks above its button, key/value output goes single-column, and install text shrinks to 11.5px so commands stay on one line.

### Named Rules
**The Hairline Ledger Rule.** Explanatory content is laid out as rows divided by 1px top hairlines, not as boxed feature cards. Boxes are kept for things that are literally output or code: sessions, tool calls, code blocks, result tiles.

## Elevation & Depth

The homepage is flat. It has no `box-shadow` anywhere. Depth comes from tonal stepping (Terminal Well below Navy Ground below Raised Navy below Card Navy) and from 1px hairlines. The only motion that suggests depth is the entrance of session turns and result tiles: a 6px rise and fade (turns also lose a 3px blur), on `cubic-bezier(.16,1,.3,1)` over 0.4 to 0.45s. Reduced motion turns both off.

Explanatory motion is separate, and each piece shows real data: the stack diagram traces one repo to its verdict (`site/trace.js`, once in view, then on request), the token-test bars draw to scale, and the report page stacks the four weighted scores up to the total. Every piece plays once, reserves its space first, and shows its final state under reduced motion.

### Named Rules
**The No-Shadow Rule.** Surfaces separate by tone and hairline, never by drop shadow or glow.

## Shapes

Gently rounded, never pill-shaped. Radii step with container size: 6px verdict chips, 8px small buttons and example chips, 10px tool-call frames and the agent-prompt button, 12px inputs, primary buttons and code blocks, 14px install block and result tiles, 16px for the session panel. Borders are always 1px. The focus ring is a 2px lime outline at 3px offset with a 6px radius. The session panel's top bar carries three muted 10px dots as window chrome. These are decorative, not a system shape.

## Components

### Buttons
- **Shape:** Gently rounded (12px for full buttons, 8px for inline copy buttons).
- **Primary:** Lime fill with Ink on Lime text. One per section. Known defect (2026-10-04): the build's button rules use `font: 700 15px/1.2 inherit`, which is an invalid shorthand that browsers drop, so `<button>` primaries render in the browser's default control font and size (visibly smaller "Check repo" next to the `<a>` "Book an audit"). The intended 700 weight at 15px is not yet shipped and is not recorded as a token. On hover it brightens slightly (`brightness(1.06)`) and lifts 1px, over a 0.15s transition.
- **Ghost:** Transparent with a Strong Hairline border and Text color. The border turns lime on hover. Used for secondary actions like "Preview".
- **Copy:** A small inline button inside a code or install bar. Transparent with a Strong Hairline border, and the border turns lime on hover. After copying, the border and text turn lime. The primary copy variant (hero install) is lime-filled and drops back to outlined lime once copied.
- **Quiet text button:** "Replay" in the session bar. No chrome, Muted Text that turns to Text on hover.

### Chips
- **Verdict chip:** Mono 800 at 12px, padding 2px 9px, 6px radius. The verdict hue is the text over a 14 to 15% tint of the same hue: GO lime, MAYBE amber, SKIP rose, CLEAN green. The chip holds the verdict word only, and the score sits beside it as plain text ("41/100").
- **Example chip:** Mono 13px on Raised Navy with a Hairline border. Hover moves the border to Strong Hairline and the text to Text. Minimum height is 34px.

### Cards / Containers
- **Result tile:** Card Navy, 14px radius, Hairline border, padding 18px 18px 16px. It has a mono repo-name header with the verdict chip top-right, a soft description, a tabular-numeral key/value facts grid, and a full-width agent-prompt button in Raised Navy with a cyan label.
- **Code block / install block:** Raised Navy, Hairline border, 12 to 14px radius, mono 13 to 14px at line-height 1.7 to 1.75. It scrolls horizontally and never wraps. The install block has a top bar (muted label left, copy button right) above a hairline. Comments are in Muted Text.
- **Shadow strategy:** None (see Elevation & Depth).

### Inputs / Fields
- **Style:** Raised Navy, Strong Hairline border, 12px radius, mono text, placeholder in muted blue-grey.
- **Focus:** A 2px lime outline at 2px offset, and the border goes transparent so the ring stands alone.

### Navigation
- **Style:** One header on every page, written by `scripts/site_chrome.py` and styled in `site/brand.css`: the dragonfly mark (34px, `site/logo-mark.svg`) plus wordmark in Text 800 at 18px, then page links in Soft Text at 14.5px that turn Text on hover, then two outlined controls on the right, GitHub and Install. Hairline below. No lime at rest in the nav; the outlined controls take a lime border on hover. As the header narrows it drops Scoring and Teams first, then the remaining links, and keeps the logo, GitHub and Install.
- **Logo files:** `logo.svg` is the master (dragonfly on its tile) and `site/logo.svg` is a byte-for-byte copy, used for the favicon, avatars and anywhere the tile is wanted. `site/logo-mark.svg` is the same dragonfly without the tile, cropped close with a lighter glow, for the header and footer where the tiled logo is too small to read. Don't redraw the wings, eyes or body in either file.
- **Footer:** One footer on every page from the same script: logo and one-line description, three link columns (Product, Learn, Project), an optional page note, and the license and limit line.

### Agent Session Panel (signature)
The defining component. It is a recessed Terminal Well panel (16px radius, Hairline border) with a muted top bar showing the session title ("invoice-service · agent session") and a Replay control. Inside, turns are labeled by speaker: user turns in Text at 15px, agent turns in Soft Text at 14px. Tool calls are framed in Raised Navy with a 10px radius. The signature line is mono in cyan, with parentheses in muted. Below it is a key/value grid with muted keys, values in Soft Text, status facts in verdict hues, and the verdict chip inline. Turns reveal one by one with the 6px rise, fade and de-blur. A muted provenance footer separated by a hairline says what is real and what is illustrative. The output shown must be real, captured tool output.

### Limit Line
A muted line (13.5px, Muted Text) placed directly under a claim. Examples: "Guidance, not a guarantee." "Heuristic checks, not a certification." The session panel's provenance footer and the badge note are the same pattern.

**The Limit-Beside-Claim Rule.** Every capability claim or shown output carries its honest limit in the same block, in Muted Text. Never in a footnote or on another page.

## Do's and Don'ts

### Do:
- **Do** keep lime to a GO verdict, one primary action per section, and interaction feedback (focus ring, hover border, copied state, caret, selection).
- **Do** put Ink on Lime (#22252b) on every lime fill.
- **Do** set displayed machine output and input (verdict chips, tool calls, key/value output, code blocks, repo inputs, inline code) in the mono stack; verdict names inside prose stay sans.
- **Do** separate surfaces with tone steps and 1px hairlines; keep the session panel darker than the page.
- **Do** lay out explanatory content as hairline-divided ledger rows; reserve boxes for output and code.
- **Do** show real, dated tool output in session panels and label anything illustrative in a provenance line.
- **Do** place a muted limit line beside every claim.
- **Do** use cyan for links and invokable things, never for decoration.

### Don't:
- **Don't** use lime for headings, decorative text, icons, borders at rest, or a second filled action in the same section.
- **Don't** use amber, rose or green outside verdicts and status facts.
- **Don't** add box-shadows, glows, or gradient fills to UI surfaces or text (the dragonfly logo and the rendered badge and report-card images are product artwork, not UI patterns).
- **Don't** add uppercase tracked eyebrow labels above headings; labels are sentence case and muted.
- **Don't** use emoji or glyph characters as icons or heading decoration.
- **Don't** wrap explanatory content in a grid of feature cards.
- **Don't** pick or self-host a display face until the owner closes that open decision.

### Older surfaces
The guides share one stylesheet, site/guide.css, built on the same tokens as the homepage. The report page (site/r.html), learn, free, lineage, about, terms and the Dickie page keep their own inline styles but were reconciled with this system on 2026-12-19: flat page ground, flat lime primary button, no gradient text, no uppercase eyebrows, no emoji, no shadows, Muted Text #a9b3c4. The report page's score-composition bar keeps its four-hue ramp, because it encodes data. site/field-notes/ has its own editorial layout and was left as it is.
