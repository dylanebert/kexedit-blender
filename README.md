# KexEdit for Blender

Shape a roller coaster in your Blender scene by adjusting the forces riders feel and how fast the train rolls. Drag a keyframe in the Graph Editor to preview the path. Confirm the edit to rebuild the track, then scrub the timeline to see the train follow it.

## Install

For **Blender 5.3 on Linux x64**. No separate KexEdit installation is needed.

1. Download `kexedit-blender.zip` from [Releases](https://github.com/dylanebert/kexedit-blender/releases). Leave it zipped
2. In Blender, open **Edit → Preferences → Get Extensions**
3. Open the menu in the upper right, choose **Install from Disk** and select the ZIP

## Shape your first ride

Set your scene’s frame rate before adding the ride. The train follows scene time in seconds, but the keyframes stay on their original frames if you change the frame rate later.

1. In the 3D Viewport, switch to Object Mode and choose **Add → Curve → KexEdit Ride**. A straight ride appears with **motion controls** selected
2. Move the pointer over the Timeline and press **Shift F6** to turn it into a Graph Editor. Drag its top edge up for more room
3. With the pointer over the graph, press **Home** to frame the curves. Select the middle keyframe on the green **Normal** curve
4. Press **G**, then **Y**, and move the mouse up or down. Click to confirm or press **Esc** to cancel

**Normal** controls the force riders feel through the seat. **Lateral** controls the sideways force. **Roll** sets how fast the train rolls, not its angle.

A new ride lasts four seconds. To extend it, move the rightmost keyframe farther right or add a keyframe beyond it.

Save the `.blend` to keep your curves. To edit them again, select **motion controls** in the Outliner.

## Can I import a ride?

Only the Taiga v6 example is supported. Its files aren’t included. If you already have `Taiga.kex` and its matching `controls.json`, put them in the same folder and choose **File → Import → KexEdit Ride (.kex)**.

You can edit the imported curves but can’t extend the ride or export a `.kex` file.
