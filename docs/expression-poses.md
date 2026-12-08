# Expression Poses

*Part of the [MetaHuman for Blender guide](HOW_TO_USE.md), Expression Editor. Previous: [Neutral Pose](neutral-pose.md). Next: [Skin Weights](skin-weights.md).*

The **Expression Poses** tab of the Expression Editor changes how an expression moves the face:
how far the brows lift, how the lips purse, how the cheeks fold in a smile.

**Open it:** in the 3D Viewport press <kbd>N</kbd>, open the **MetaHuman** tab and expand
**Expression Editor**, or use the **MetaHuman** menu in the top bar → **Expression Editor**.
Save your .blend file first: your changes go into a working copy of the DNA next to it.

The Expression Editor has four tabs; the others have their own pages:
[Neutral Pose](neutral-pose.md), [Skin Weights](skin-weights.md) and
[Joints Matching](joints-matching.md).

![The Expression Editor on its Expression Poses tab with numbered steps: 1 the rig picker, 2 the tabs, 3 the expression list, 4 Sculpt Expression and Apply Sculpt, 5 Propagation](images/howto/steps/expression.jpg)

## Change an expression, step by step

1. **Pick the character's rig** in the field at the top, then click the refresh button at its
   right (**Refresh Expressions**) to fill the list.
2. **Open the Expression Poses tab.**
3. **Pick an expression** in the list, for example `browDownL`. **Preview Selected** shows it on
   the face; **Neutral** returns the face to rest.
4. **Sculpt it:**
   1. Click **Sculpt Expression.** You get a new object, `SCULPT_<expression>`, a copy of the head
      in that expression. The head itself is hidden meanwhile.
   2. Select `SCULPT_<expression>` in the Outliner and switch to **Sculpt Mode** (the new object
      isn't selected for you).
   3. Sculpt the change, then **go back to Object Mode.**
   4. Click **Apply Sculpt.** The change becomes the expression's corrective shape, the sculpt
      object is deleted (tick **Keep Sculpt Mesh** to keep it) and the head comes back. It uses
      the sculpt object made for the character picked in the editor, never another character's.
      If that character has several, it uses the active object, or else the one made for the
      selected expression.
5. **Before you apply, choose the Propagation.** It decides what happens to the combination
   shapes that build on this expression:
   - **Keep Combinations** takes the change out of them again, so combined poses look the same as
     before;
   - **Carry Into Combinations** leaves them alone, so the change shows in every combination.

   **Propagation Strength** sets how much of the change Keep Combinations takes out. Expressions
   you lock with **Toggle Lock** are never changed.

When you're done, click **Face Board** in the [Face Rig](face-rig.md) panel: these buttons switch
the face to Raw Attributes, so the board doesn't drive the face until you do.

## See the face as the game shows it

You sculpt on LOD 0, but a game can show the face at a lower level of detail. There RigLogic runs
fewer corrective shapes, joints and wrinkle maps, and a level of detail can have no corrective
shapes at all: a sculpt then doesn't show in the game, while the joints still move the face.

- **Game LOD**, under the tabs: set it to the level of detail your game shows the face at. The
  lines below it count what that level keeps of LOD 0's shapes, joints and wrinkle maps. A line in
  red means it keeps none.
- **The selected expression:** the box under the list says what it still moves at the game LOD.
  For a corrective expression, the count is for its own correction only: **Preview Selected** also
  turns on the expressions it corrects. In the list, a closed eye marks an expression that moves
  the face at LOD 0 but not at all at the game LOD.
- **Sculpt box:** a warning tells you when the game LOD doesn't use the selected expression's
  shape, so a sculpt of it won't show in the game.
- **Preview**, next to Game LOD: shows the face at that level of detail, with its own meshes and
  RigLogic running at that level. Click it again to go back.
  - The meshes are the character's own meshes of that level if it was assembled with them, even
    from a hidden collection. Otherwise they are built for the preview and left out of
    [Export to Unreal](export-to-unreal.md).
  - The preview shows them through a collection of its own, hidden from the scene's other view
    layers, and removes that collection when it ends. Anything you put in that collection then
    moves to the scene's collection; a copy of a preview mesh becomes an ordinary mesh. A view
    layer you add while the preview is on shows both levels of detail until it ends.
  - The meshes the preview brings in can't be selected and don't render. The character's sculpt
    mesh is hidden until the preview ends. The meshes it hides keep their shapes as they were.
  - Joints the game doesn't move at that level of detail are at rest, as in the game. When the
    preview ends, bones it moved or put at rest get their pose back, unless a rig of the character
    drives them then, or you posed them during the preview.
  - **Sculpt Expression**, **Apply Sculpt** and the other tools that work on the head's meshes end
    the preview first, because you sculpt on LOD 0. In the [Pose Editor](pose-editor.md), so do
    **Edit Selected** for a head pose, any other change to the head's DNA, and **Export DNA** with
    **Include Geometry**.

The LOD setting of the [Face Rig](face-rig.md) panel stays as it was. While the preview is on, that
panel says which level of detail the face shows.

## Working with the expression graph

Expressions build on each other: a combination shape such as a smile with the jaw open depends on
the smile and on the open jaw.

- **Correctives** shows the combination shapes in the list too.
- **Upstream**, **Downstream** and **Both** mark the expressions the selected one depends on, the
  ones that depend on it, or both. **Isolate** then shows only that branch in the list, and
  **Highlight** picks out the expression you selected last. The colour menu next to **Toggle Lock**
  gives an expression a colour of its own.
- **Preview Selected** shows the selected expression on the face, with every other control at
  zero; **Neutral** returns the face to rest.
- **Preview Downstream** makes preview meshes (`PREVIEW_<name>`, in the `MFB_Previews`
  collection) of up to 24 combination shapes that depend on the selected expression
  (**Unlocked Only**: just the unlocked ones); the bin button deletes them.

## Bookmarks, Animation and Files

- Save groups of expressions as **Bookmarks**. Eye and full-face presets are included.
- Make a **Range-of-Motion Animation** to check every expression.
- Save and load a **Settings File**.

## Saving your work

- Your changes go into the working copy of the DNA next to your .blend file (`<name>_edit.dna`,
  numbered if that name is taken), which the live rig reads.
- **Save MetaHuman DNA** writes them to a DNA file of your own: set **File** to a path ending in
  `.dna` first.
- **Export FBX** writes the head as Y-up or Z-up, to a **File** path ending in `.fbx`.

To use the new DNA in Unreal, see [Export to Unreal](export-to-unreal.md).

## If something doesn't work

- **The buttons are greyed out** and the panel says *Load or pick an assembled head*. Pick the
  rig at the top (step 1).
- **The list is empty, or a button gives a Python error.** Click the refresh button next to the
  rig picker so the list fills, and select an expression in it.
- **"No sculpt mesh for …".** The character picked in the editor has no sculpt object: click
  **Sculpt Expression** before **Apply Sculpt**. A sculpt object made for another character
  doesn't count.
- **"… has 2 sculpt meshes".** Click the one to apply in the Outliner so it's the active object,
  or select its expression in the list. Or delete the ones you kept from earlier (**Keep Sculpt
  Mesh**).
- **A sculpt object from an earlier version isn't used.** Older sculpt objects don't say which
  character they belong to. With more than one character in the file, make a new one with
  **Sculpt Expression**.
- **"A modifier on … changes its vertex count".** A modifier on the head (Subdivision Surface,
  Decimate, Weld…) gives it more or fewer vertices than the sculpt object. Turn it off in the
  viewport, then click **Apply Sculpt** again.
- **The sculpt didn't take.** Go back to Object Mode before you click **Apply Sculpt**.
- **The face stays in an expression, and the board doesn't move it.** Click **Neutral**, then
  **Face Board** in the Face Rig panel.
- **The Game LOD box says *Refresh the expressions to see what it keeps*.** Click the refresh
  button next to the rig picker.
- **The face still shows a lower level of detail after reopening the file.** The game LOD preview
  is saved with the .blend file. Click **Preview** next to Game LOD to end it.
- **The status says *the face rig isn't running*.** The preview shows the meshes of that level of
  detail, but nothing moves them: the face has no face board, and nothing has switched it to its
  raw attributes yet. Click **Preview Selected** or **Neutral** in the Expression Editor, which drive
  the face from its raw attributes: the preview stays on and the face moves at that level of detail.
  Or assemble the character with its face board.
- **"Finish editing the pose in the Pose Editor first".** The Pose Editor holds the head while you
  edit a pose. Click **Finish Editing** there, then **Preview**.
- **"Set File to a .dna path"** (or *.fbx path*). Fill in **File** under *Bookmarks, Animation
  and Files* with the right extension.
