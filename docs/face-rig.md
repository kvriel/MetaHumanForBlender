# Face Rig

*Part of the [MetaHuman for Blender guide](HOW_TO_USE.md). Previous: [Character Assembler](character-assembler.md). Next: [Neutral Pose](neutral-pose.md).*

The **Face Rig** panel controls how you drive the face of an [assembled character](character-assembler.md).

**Open it:** in the 3D Viewport press <kbd>N</kbd>, open the **MetaHuman** tab and expand
**Face Rig**. It is in the sidebar only, not in the top-bar menu.

![The Face Rig panel floating beside the character's head, with the face board and the TWEAKERS head to the right of it](images/howto/face_rig.jpg)

## Face Board or Raw Attributes

Each rig in the file has a row with two buttons:

- **Face Board:** you animate the knobs on the board beside the head. This is the normal choice.
- **Raw Attributes:** you animate the control attributes on `FACIAL_C_FacialRoot` directly.
  These are the same curves Unreal reads.

Only one of them drives the face at a time. If you move a knob and the face doesn't follow, check
that **Face Board** is chosen here (see [below](#if-something-doesnt-work)).

## Move the face with the board, step by step

The face board is its own object, an armature named after the rig with `_faceboard` at the end,
such as `Melanie_rig_faceboard`. Each yellow knob is one of its bones, so you move the knobs in
**Pose Mode**.

![Step 1 and 2: the Outliner with Melanie_rig_faceboard highlighted, and the Object Mode menu at the top left of the 3D Viewport](images/howto/steps/face_board_select.jpg)

1. **Select the board.** In the **Outliner** (top right of the window), click the object whose
   name ends in `_faceboard`. You can also click one of its knobs in the viewport while you are in
   Object Mode.
2. **Switch to Pose Mode.** Open the **Object Mode** menu at the top left of the 3D Viewport and
   pick **Pose Mode**, or press <kbd>Ctrl</kbd>+<kbd>Tab</kbd> with the mouse over the viewport.
   If Pose Mode isn't in the menu, the active object is a mesh, not the board: go back to step 1.

![Step 2 to 4: Pose Mode on, the Tweak tool picked in the toolbar, and the left mouth-corner knob pulled up so the character smiles on one side, with a close-up of the knob in its frame](images/howto/steps/face_board_move.jpg)

3. **Pick the Tweak tool,** the top button of the toolbar on the left of the viewport (press
   <kbd>T</kbd> if the toolbar is hidden). With the default *Select Box* tool, dragging draws a
   selection box instead of moving a knob.
4. **Drag a yellow knob.** Or click a knob, press <kbd>G</kbd>, move the mouse and click to
   confirm. Each knob moves only inside its frame, and most of them only up and down; the square
   ones (eyes, jaw, mouth) also move sideways.
5. **Key it.** Click **Key Face** in the Face Rig panel to key every knob and the eye aim at the
   current frame, or select knobs and press <kbd>I</kbd>. Scrub the timeline to play it back.

| Eyes | Surprise | Frown |
|:---:|:---:|:---:|
| ![The eyes looking to one side, then the other, and blinking, as the eye and blink knobs on the board move](images/anim/look.gif) | ![The brows rising, the eyes widening and the jaw dropping as the brow, blink and jaw knobs move](images/anim/surprise.gif) | ![The brows pulling down, the nose wrinkling and the mouth corners dropping as their knobs move](images/anim/frown.gif) |
| The eye and blink knobs | Brows, eyes and jaw | Brows, nose and mouth corners |

The wrinkle maps switch on by themselves as the expression changes (in Material Preview or
Rendered view).

## Bake the animation for playback and rendering

The face rig runs while you work: it reads the board (and the body pose) and moves the face. **Bake
Rig Animation** keys what it gives on every frame, so the animation plays and renders from those
keys. Bake before you review the playback or render, and bake again after you change the animation
or the rig (the Expression Editor or the Pose Editor).

1. **Set the scene's frame range** (Start and End in the Timeline) to the frames you want baked.
2. **Click Bake Rig Animation** on the character's row in the Face Rig panel. A progress bar runs
   along the bottom of the window. Press <kbd>Esc</kbd> to stop: nothing changes and the frame
   goes back to where it was.
3. When it ends, the row says *Baked frames …*. Scrub or play the timeline, or render.

What it keys, in actions of their own named `MFB_bake_<rig>…`, each played by an NLA track named
**MFB Bake**:

- the location, rotation and scale of every bone the face and body rigs drive;
- the shape-key values of the head meshes;
- the wrinkle-map values the skin material reads.

Your own keys (the face board, the body, the raw attributes) stay as they are, and you keep
animating with them. Baking again replaces only the **MFB Bake** actions. **Un-bake** removes them.
Each character bakes on its own, from the scene it is in: the button is greyed out in other scenes.

## The board's layout

![The head smiling, posed from the face board: the main board laid out like a face, with panels for lips, tongue and cheeks, and the TWEAKERS head](images/face_board.jpg)

- **Main board:** shaped like a face. Each knob sits over the part of the face it moves: brows,
  eyes, nose, mouth, jaw and neck.
- **Left panels:** sticky lips, lip shapes (towards, purse, funnel) and lip tension (bite, press,
  tighten).
- **Right panels:** the tongue, lips together and press, and cheeks blow.
- **TWEAKERS head:** the fine controls, such as face scrunch, eyelids, nasolabial folds, lip
  thickness and roll, teeth and the mouth corners.
- **Limits:** each knob's frame shows how far it can move.

## The other controls

- **Eyes Look at Aim:** points the eyes at the aim control (0 = off, 1 = fully on). This is the
  lower switch in the **SWITCHES** frame on the main board: slide the knob to the right end to
  switch it on, to the left end to switch it off. It starts off. While it's on, the eye aim shows
  in front of the face. It is part of the board, so you move it in **Pose Mode** like the knobs:
  drag the red frame to move both eyes' target, or a yellow ring to move one eye's. The rings stay
  inside the frame: to look further, move the frame. A thin line
  runs from each eye to the middle of its ring.
- **Convergence:** the slider under the eye aim frame. Slide it right and both rings move to the
  middle of the frame, so the eyes turn in to look at one point.
- **Board Follows Head / Aim Follows Head:** keeps the board and the aim with the head as it turns.
  These are the two switches at the bottom right of the board, **face GUI follow head** and
  **eyes aim follow head**: slide a knob to the right end to switch it on, to the left end to
  switch it off. Both start on.
- The sliders in the panel move the same switch knobs, and **Key Face** keys the switches with the
  other knobs.
- **Reset Face:** returns every board knob to neutral, except the switches. It doesn't change the
  raw attributes.
- **Key Face:** sets a keyframe on every face control at the current frame: the board knobs and
  the eye aim, or the raw attributes in Raw Attributes mode. In Raw Attributes mode it first ends
  a game LOD preview of the Expression Editor, so the wrinkle values it keys are your character's.
- **LOD:** the level of detail the face rig runs at, next to the rig's name. A lower LOD drives
  fewer face joints: when you switch to it, the joints it doesn't drive go to rest, as in the game.

## If something doesn't work

- **Dragging a knob draws a box instead.** The *Select Box* tool is active: pick the **Tweak**
  tool (step 3) or use <kbd>G</kbd>.
- **Clicking a knob selects the whole board, and it moves as one piece.** You are in Object Mode:
  switch to Pose Mode (step 2). Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> if you moved the board.
- **The knob moves, but the face doesn't.**
  - The face is set to **Raw Attributes.** Click **Face Board** in the Face Rig panel. The
    [Expression Editor](expression-poses.md) switches the face to Raw Attributes when you use
    **Preview Selected**, **Neutral**, **Sculpt Expression** or **Apply Sculpt**, or make a
    range-of-motion animation, and it doesn't switch back by itself.
  - The **[Pose Editor](pose-editor.md) is editing a face (neck) pose.** The face rig pauses
    while it edits: click **Finish Editing** there.
  - The board was renamed or deleted. Assemble the character again to get a new one.
- **The knob won't move one way.** It is at the edge of its frame, or that knob only moves up and
  down.
- **You see two rigs in the panel.** With **Combine Skeletons** off, the body rig is listed too;
  use the buttons on the head rig's row, and bake both rows.
- **The render doesn't show your latest change.** The bake still holds the old animation: click
  **Bake Rig Animation** again.
- **"Nothing baked: …'s own action … keys N channels the rig writes".** Your own action keys bones
  the rig drives (a motion capture that keys every bone, for example). An action plays over NLA
  tracks, so the bake couldn't show the rig there, and nothing is baked. Delete those channels from
  your action (in the Graph Editor or the Dope Sheet), then bake again.
- **"Nothing baked: … has its NLA turned off"** or **"… plays only its soloed NLA track".** The bake
  plays from an NLA track. In the NLA editor, turn the datablock's NLA back on, or un-solo the
  track, then bake again.
- **"Nothing baked: … has a driver on …".** A driver of yours sets a channel the rig writes, and a
  driver wins over keys. Remove or mute the driver (right-click the value), then bake again.
- **"Nothing baked: The shape keys of … are shared with …".** Two characters use the same head
  mesh, so they share one set of shape keys, which can't play two faces. Select the head and use
  **Object > Relations > Make Single User > Object & Data**, then bake again.
- **"… no strip is the one the bake made".** You renamed the bake's track or strip, or deleted it
  and play its action from a strip of your own. Un-bake and Bake leave strips they can't tell are
  theirs. Give the bake's track and strip back their names (**MFB Bake**), or delete the strips you
  don't want, then try again.
- **"Finish editing the pose in the Pose Editor first"** or **"End the Game LOD preview first".**
  The bake keys the rig as it runs for your character: click **Finish Editing** in the Pose Editor,
  or **Preview** again in the Expression Editor to end the game LOD preview.
- **Dark marks along the eyelid crease when the eyes close, or in the corners of the mouth.** The
  character was assembled with version 1.0.7 or earlier, which kept every normal of the DNA, some of
  which point into the skin when the face folds. Assemble the character again: the head now keeps
  the DNA's normals only where they lie close to the surface.

To bring the animation into Unreal, see [Export to Unreal](export-to-unreal.md).
