# kexedit for blender

shape a roller coaster by editing motion curves in Blender’s Graph Editor.

## quick start

1. download the zip for your platform from [releases](https://github.com/dylanebert/kexedit-blender/releases)
2. in **Edit → Preferences → Get Extensions**, open the top-right menu and choose **Install from Disk**. select the zip
3. in Object Mode, choose **Add → Curve → KexEdit Ride**
4. hover over the Timeline and press **Shift F6** to open the Graph Editor. press **Home** to frame the curves
5. drag the middle key on the green **Normal** curve up to bend the path. release to rebuild the track

## ride settings

select **editable motion** and open **Object Properties → KexEdit Ride**. **Initial velocity** applies before the first step. mass and rail offsets are measured from the heartline; negative values are below it.

## sections

in the Graph Editor, expand the ride’s name under **editable motion**. if the graph is empty, select the track and click **Show Motion Curves** in the graph header.

turn off **Ride → Show Extrapolation** to see only the keyed intervals. group names show the frame range. at a shared boundary, the playhead is in the later group.

1. place the playhead inside the ride and choose **Ride → Split at Playhead**. split again to isolate an interval
2. move the playhead into that interval. in **Ride**, choose **Normal** or **Pitch rate** for pitch, and **Lateral** or **Yaw rate** for yaw. each choice resets just that channel. normal starts at 1 g, lateral at 0 g and rates at 0 rad/s
3. choose **Velocity target** to add a curve in m/s, or **Free** to remove it

splitting preserves the sampled motion. changing a quantity can change the rest of the path. after a split, moving keys does not move section boundaries. imported sampled v6 and supported legacy rides split automatically wherever a controlled quantity changes.

extension: gpl-3.0-or-later, see [`LICENSE`](LICENSE). first-party code in `kexedit-solve` and `kexedit-blitz`: mit, see [`LICENSE-RUNTIME`](LICENSE-RUNTIME). third-party terms are in `THIRD_PARTY_NOTICES.txt` in the zip.
