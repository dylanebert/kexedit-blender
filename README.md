# kexedit for blender

shape a roller coaster by editing force and roll curves in Blender’s Graph Editor.

## quick start

1. download the zip for your platform from [releases](https://github.com/dylanebert/kexedit-blender/releases)
2. in **Edit → Preferences → Get Extensions**, open the top-right menu and choose **Install from Disk**. select the zip
3. in Object Mode, choose **Add → Curve → KexEdit Ride**
4. hover over the Timeline and press **Shift F6** to open the Graph Editor. press **Home** to frame the curves
5. drag the middle key on the green **Normal** curve up to bend the path. release to rebuild the track

## ride settings

select **motion controls** and open **Object Properties → KexEdit Ride**. initial speed is the speed before the first step. a speed override sets a target during a section. mass and rail offsets are measured from the heartline; negative values are below it.

## sections

in the Graph Editor, expand **Ride motion**. turn off **Ride → Show Extrapolation** to see only the keyed intervals. group names show the frame range. at a shared boundary, the playhead is in the later group.

1. place the playhead inside the ride and choose **Ride → Split at Playhead**. split again to isolate an interval
2. move the playhead into that interval. choose **Ride → Geometric Rates** to replace force channels with zero pitch and yaw rates in rad/s, or **Forces** to replace rates with 1 g normal and 0 g lateral. roll stays editable in either mode
3. choose **Override Speed** to add a speed curve in m/s, or **Free Speed** to remove it

splitting preserves the sampled motion. changing mode resets the affected controls and can change the rest of the path. after a split, moving keys does not move section boundaries. imported sampled v6 and supported legacy rides split automatically wherever a controlled quantity changes.

extension: gpl-3.0-or-later, see [`LICENSE`](LICENSE). first-party code in `kexedit-solve` and `kexedit-blitz`: mit, see [`LICENSE-RUNTIME`](LICENSE-RUNTIME). third-party terms are in `THIRD_PARTY_NOTICES.txt` in the zip.
