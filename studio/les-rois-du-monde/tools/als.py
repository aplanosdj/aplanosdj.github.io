"""Ableton Live 12 set (.als) writer: MIDI tracks, empty audio tracks, return tracks, locators.

Adapted from als-generator by Daito Manabe (MIT, see LICENSES/als-generator-MIT.txt),
https://github.com/daitomanabe/als-generator at commit 955c954. Provenance of the XML forms:

* MIDI tracks and MIDI clips: references/als_generator.py (its sets are reported as opening in "Live 12");
* audio tracks, return tracks, sends, locators, main and pre-hear tracks: scripts/build_als.py (its sets
  are reported as opening in Live 12.4.16).

Forms neither reference wrote (not yet opened in Live by anyone): a deactivated track (Speaker
Manual false, on CHORD MAP in the main set only), sends on MIDI tracks, return tracks without devices,
empty audio tracks in the same set as MIDI tracks, and one shared counter for the Pointee namespace
(the layout format.md recommends). The backup set avoids the first four and, with pointee_start,
numbers Pointee elements from 19700 exactly as als_generator.py does.

NextPointeeId is computed from the largest Id actually written (gate 3 of the QA notes).
Documents are written as Live 12.3 documents (MinorVersion 12.0_12300): they need Live 12.3 or
later. No devices are written: instruments and effects are added in Live (see GUIDE.md).
"""
from __future__ import annotations

import gzip
import math
from collections import defaultdict
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

MINOR_VERSION = "12.0_12300"
N_SCENES = 8
VOL_MIN = 0.0003162277571  # -inf dB
VOL_MAX = 1.99526238        # +6 dB


class IDAlloc:
    """Ids of the Pointee namespace. By default one counter for everything (format.md: 'issue Ids from
    one shared allocator'). With pointee_start, <Pointee Id> elements come from their own counter, as in
    the reference als_generator.py (aid from 1, pid from 19700)."""

    def __init__(self, start: int, pointee_start: int | None = None):
        self._next = start
        self._pointee = pointee_start

    def next(self) -> int:
        v = self._next
        self._next += 1
        return v

    def pointee(self) -> int:
        if self._pointee is None:
            return self.next()
        v = self._pointee
        self._pointee += 1
        return v


def esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def g(v) -> str:
    """Number formatting used for every float written (no exponent for normal values)."""
    v = float(v)
    if v == int(v) and abs(v) < 1e12:
        return str(int(v))
    return f"{v:.12g}"


def db_to_lin(db: float) -> float:
    return min(max(10 ** (db / 20.0), VOL_MIN), VOL_MAX)


# ---------------------------------------------------------------- data model
@dataclass
class Clip:
    start: float            # beats (quarter notes) on the arrangement
    length: float           # beats
    name: str
    notes: list             # (pitch, time_in_clip_beats, duration_beats, velocity)
    color: int | None = None


@dataclass
class Track:
    name: str
    color: int
    kind: str = "midi"      # "midi" or "audio"
    volume_db: float = 0.0
    pan: float = 0.0
    sends_db: list = field(default_factory=list)   # one value per return track; <= -70 means off
    clips: list = field(default_factory=list)
    muted: bool = False     # track activator off (Speaker Manual = false)


@dataclass
class ReturnTrack:
    name: str
    color: int


# ---------------------------------------------------------------- XML pieces (forms from als-generator)
MPE = ('<MpeSettings><ZoneType Value="0"/><FirstNoteChannel Value="1"/><LastNoteChannel Value="15"/></MpeSettings>'
       '<MpePitchBendUsesTuning Value="true"/>')


def xml_on_bool(aid):
    return (f'<On><LomId Value="0"/><Manual Value="true"/><AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget>'
            f'<MidiCCOnOffThresholds><Min Value="64"/><Max Value="127"/></MidiCCOnOffThresholds></On>')


def xml_routing_midi():
    return (f'<AudioInputRouting><Target Value="AudioIn/External/S0"/><UpperDisplayString Value="Ext. In"/><LowerDisplayString Value="1/2"/>{MPE}</AudioInputRouting>'
            f'<MidiInputRouting><Target Value="MidiIn/External.All/-1"/><UpperDisplayString Value="Ext: All Ins"/><LowerDisplayString Value=""/>{MPE}</MidiInputRouting>'
            f'<AudioOutputRouting><Target Value="AudioOut/Main"/><UpperDisplayString Value="Master"/><LowerDisplayString Value=""/>{MPE}</AudioOutputRouting>'
            f'<MidiOutputRouting><Target Value="MidiOut/None"/><UpperDisplayString Value="None"/><LowerDisplayString Value=""/>{MPE}</MidiOutputRouting>')


def xml_routing_audio():
    return (f'<AudioInputRouting><Target Value="AudioIn/External/M0"/><UpperDisplayString Value="Ext. In"/><LowerDisplayString Value="1"/>{MPE}</AudioInputRouting>'
            f'<MidiInputRouting><Target Value="MidiIn/External.All/-1"/><UpperDisplayString Value="Ext: All Ins"/><LowerDisplayString Value=""/>{MPE}</MidiInputRouting>'
            f'<AudioOutputRouting><Target Value="AudioOut/Main"/><UpperDisplayString Value="Master"/><LowerDisplayString Value=""/>{MPE}</AudioOutputRouting>'
            f'<MidiOutputRouting><Target Value="MidiOut/None"/><UpperDisplayString Value="None"/><LowerDisplayString Value=""/>{MPE}</MidiOutputRouting>')


def xml_routing_main():
    return (f'<AudioInputRouting><Target Value="AudioIn/External/S0"/><UpperDisplayString Value="Ext. In"/><LowerDisplayString Value="1/2"/>{MPE}</AudioInputRouting>'
            f'<MidiInputRouting><Target Value="MidiIn/External.All/-1"/><UpperDisplayString Value="Ext: All Ins"/><LowerDisplayString Value=""/>{MPE}</MidiInputRouting>'
            f'<AudioOutputRouting><Target Value="AudioOut/External/S0"/><UpperDisplayString Value="Ext. Out"/><LowerDisplayString Value="1/2"/>{MPE}</AudioOutputRouting>'
            f'<MidiOutputRouting><Target Value="MidiOut/None"/><UpperDisplayString Value="None"/><LowerDisplayString Value=""/>{MPE}</MidiOutputRouting>')


def xml_automation_lanes(sel_dev=1, sel_env=0, height=68):
    return (f'<AutomationLanes><AutomationLanes><AutomationLane Id="0"><SelectedDevice Value="{sel_dev}"/><SelectedEnvelope Value="{sel_env}"/>'
            f'<IsContentSelectedInDocument Value="false"/><LaneHeight Value="{height}"/></AutomationLane></AutomationLanes>'
            f'<AreAdditionalAutomationLanesFolded Value="false"/></AutomationLanes>')


def xml_device_header(aid, pointee_id):
    return (f'<LomId Value="0"/><LomIdView Value="0"/><IsExpanded Value="true"/><BreakoutIsExpanded Value="false"/>{xml_on_bool(aid)}'
            f'<ModulationSourceCount Value="0"/><ParametersListWrapper LomId="0"/><Pointee Id="{pointee_id}"/>'
            f'<LastSelectedTimeableIndex Value="0"/><LastSelectedClipEnvelopeIndex Value="0"/><LastPresetRef><Value/></LastPresetRef>'
            f'<LockedScripts/><IsFolded Value="false"/><ShouldShowPresetName Value="false"/><UserName Value=""/><Annotation Value=""/>'
            f'<SourceContext><Value/></SourceContext><MpePitchBendUsesTuning Value="true"/><ViewData Value="{{}}" />')


def xml_speaker(aid, on=True):
    return (f'<Speaker><LomId Value="0"/><Manual Value="{"true" if on else "false"}"/><AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget>'
            f'<MidiCCOnOffThresholds><Min Value="64"/><Max Value="127"/></MidiCCOnOffThresholds></Speaker>')


def xml_param(name, value, lo, hi, aid, has_mod=False):
    s = (f'<{name}><LomId Value="0"/><Manual Value="{value}"/><MidiControllerRange><Min Value="{lo}"/><Max Value="{hi}"/></MidiControllerRange>'
         f'<AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget>')
    if has_mod:
        s += f'<ModulationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></ModulationTarget>'
    return s + f'</{name}>'


def xml_sends(aid, values):
    if not values:
        return "<Sends/>"
    out = ""
    for sid, v in enumerate(values):
        out += (f'<TrackSendHolder Id="{sid}"><Send><LomId Value="0"/><Manual Value="{g(v)}"/>'
                f'<MidiControllerRange><Min Value="{VOL_MIN}"/><Max Value="1"/></MidiControllerRange>'
                f'<AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget>'
                f'<ModulationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></ModulationTarget></Send><EnabledByUser Value="true"/></TrackSendHolder>')
    return f"<Sends>{out}</Sends>"


def xml_mixer(aid, pointee_id, volume=1.0, pan=0.0, sends=None, speaker_on=True):
    return (f'<Mixer><LomId Value="0"/><LomIdView Value="0"/><IsExpanded Value="true"/><BreakoutIsExpanded Value="false"/>{xml_on_bool(aid)}'
            f'<ModulationSourceCount Value="0"/><ParametersListWrapper LomId="0"/><Pointee Id="{pointee_id}"/>'
            f'<LastSelectedTimeableIndex Value="0"/><LastSelectedClipEnvelopeIndex Value="0"/><LastPresetRef><Value/></LastPresetRef>'
            f'<LockedScripts/><IsFolded Value="false"/><ShouldShowPresetName Value="false"/><UserName Value=""/><Annotation Value=""/>'
            f'<SourceContext><Value/></SourceContext><MpePitchBendUsesTuning Value="true"/><ViewData Value="{{}}" />'
            f'{xml_sends(aid, sends)}{xml_speaker(aid, speaker_on)}<SoloSink Value="false"/><PanMode Value="0"/>'
            f'{xml_param("Pan", g(pan), "-1", "1", aid, True)}'
            f'{xml_param("SplitStereoPanL", "-1", "-1", "1", aid, True)}'
            f'{xml_param("SplitStereoPanR", "1", "-1", "1", aid, True)}'
            f'{xml_param("Volume", g(volume), str(VOL_MIN), str(VOL_MAX), aid, True)}'
            f'<ViewStateSessionTrackWidth Value="93"/>'
            f'<CrossFadeState><LomId Value="0"/><Manual Value="1"/><AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget>'
            f'<MidiControllerRange><Min Value="0"/><Max Value="2"/></MidiControllerRange></CrossFadeState><SendsListWrapper LomId="0"/></Mixer>')


def xml_clip_slots(n=N_SCENES):
    return "".join(f'<ClipSlot Id="{i}"><LomId Value="0"/><ClipSlot><Value/></ClipSlot><HasStop Value="true"/><NeedRefreeze Value="true"/></ClipSlot>'
                   for i in range(n))


def xml_modulation_targets(aid):
    names = ("Volume", "Transposition", "TransientEnvelope", "GrainSize", "Flux", "SampleOffset", "ComplexProFormants", "ComplexProEnvelope")
    return "".join(f'<{n}ModulationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></{n}ModulationTarget>' for n in names)


def xml_sequencer_tail():
    return ('<PitchViewScrollPosition Value="-1073741824"/><SampleOffsetModulationScrollPosition Value="-1073741824"/>'
            '<Recorder><IsArmed Value="false"/><TakeCounter Value="1"/></Recorder>')


def xml_freeze_sequencer(aid, pointee_id, slots=N_SCENES):
    slot_xml = f"<ClipSlotList>{xml_clip_slots(slots)}</ClipSlotList>" if slots else "<ClipSlotList/>"
    return (f'<FreezeSequencer>{xml_device_header(aid, pointee_id)}{slot_xml}<MonitoringEnum Value="1"/>'
            f'<KeepRecordMonitoringLatency Value="true"/><Sample><ArrangerAutomation><Events/><AutomationTransformViewState>'
            f'<IsTransformPending Value="false"/><TimeAndValueTransforms/></AutomationTransformViewState></ArrangerAutomation></Sample>'
            f'{xml_modulation_targets(aid)}{xml_sequencer_tail()}</FreezeSequencer>')


def xml_midi_controllers(aid):
    s = "<MidiControllers>"
    for i in range(131):
        lock = "1" if i in (1, 11, 66) else "0"
        s += f'<ControllerTargets.{i} Id="{aid.next()}"><LockEnvelope Value="{lock}"/></ControllerTargets.{i}>'
    return s + "</MidiControllers>"


def xml_track_head(name, color):
    return (f'<LomId Value="0"/><LomIdView Value="0"/><IsContentSelectedInDocument Value="false"/><PreferredContentViewMode Value="0"/>'
            f'<TrackDelay><Value Value="0"/><IsValueSampleBased Value="false"/></TrackDelay>'
            f'<Name><EffectiveName Value="{esc(name)}"/><UserName Value="{esc(name)}"/><Annotation Value=""/><MemorizedFirstClipName Value=""/></Name>'
            f'<Color Value="{color}"/><AutomationEnvelopes><Envelopes/></AutomationEnvelopes><TrackGroupId Value="-1"/>')


# ---------------------------------------------------------------- clips and tracks
def midi_clip_xml(clip: Clip, clip_id: int, default_color: int) -> str:
    by_pitch = defaultdict(list)
    for (pitch, t, d, v) in clip.notes:
        if not (0 <= pitch <= 127):
            raise ValueError(f"pitch out of range in clip {clip.name}: {pitch}")
        if t < 0 or d <= 0 or t + d > clip.length + 1e-9:
            raise ValueError(f"note outside clip {clip.name}: {(pitch, t, d, v)} (length {clip.length})")
        by_pitch[pitch].append((t, d, max(1, min(127, int(round(v))))))
    kt_xml, note_id = "", 1
    for kt_id, pitch in enumerate(sorted(by_pitch)):
        ev = ""
        for t, d, v in sorted(by_pitch[pitch]):
            ev += f'<MidiNoteEvent Time="{g(t)}" Duration="{g(d)}" Velocity="{v}" OffVelocity="64" NoteId="{note_id}"/>'
            note_id += 1
        kt_xml += f'<KeyTrack Id="{kt_id}"><Notes>{ev}</Notes><MidiKey Value="{pitch}"/></KeyTrack>'
    L, s = clip.length, clip.start
    color = default_color if clip.color is None else clip.color
    return (
        f'<MidiClip Id="{clip_id}" Time="{g(s)}">'
        f'<LomId Value="0"/><LomIdView Value="0"/>'
        f'<CurrentStart Value="{g(s)}"/><CurrentEnd Value="{g(s + L)}"/>'
        f'<Loop><LoopStart Value="0"/><LoopEnd Value="{g(L)}"/><StartRelative Value="0"/>'
        f'<LoopOn Value="true"/><OutMarker Value="{g(L)}"/>'
        f'<HiddenLoopStart Value="0"/><HiddenLoopEnd Value="{g(L)}"/></Loop>'
        f'<Name Value="{esc(clip.name)}"/><Annotation Value=""/>'
        f'<Color Value="{color}"/>'
        f'<LaunchMode Value="0"/><LaunchQuantisation Value="0"/>'
        f'<TimeSignature><TimeSignatures><RemoteableTimeSignature Id="0">'
        f'<Numerator Value="4"/><Denominator Value="4"/><Time Value="0"/>'
        f'</RemoteableTimeSignature></TimeSignatures></TimeSignature>'
        f'<Envelopes><Envelopes/></Envelopes>'
        f'<ScrollerTimePreserver><LeftTime Value="0"/><RightTime Value="{g(L)}"/></ScrollerTimePreserver>'
        f'<TimeSelection><AnchorTime Value="0"/><OtherTime Value="0"/></TimeSelection>'
        f'<Legato Value="false"/>'
        f'<Ram Value="false"/>'
        f'<GrooveSettings><GrooveId Value="-1"/></GrooveSettings>'
        f'<Disabled Value="false"/>'
        f'<VelocityAmount Value="0"/>'
        f'<FollowAction><FollowTime Value="4"/><IsLinked Value="true"/><LoopIterations Value="1"/>'
        f'<FollowActionA Value="4"/><FollowActionB Value="0"/><FollowChanceA Value="100"/>'
        f'<FollowChanceB Value="0"/><JumpIndexA Value="1"/><JumpIndexB Value="1"/>'
        f'<FollowActionEnabled Value="false"/></FollowAction>'
        f'<Grid><FixedNumerator Value="1"/><FixedDenominator Value="16"/>'
        f'<GridIntervalPixel Value="20"/><Ntoles Value="2"/><SnapToGrid Value="true"/><Fixed Value="true"/></Grid>'
        f'<FreezeStart Value="0"/><FreezeEnd Value="0"/>'
        f'<IsWarped Value="true"/>'
        f'<TakeId Value="1"/>'
        f'<IsInKey Value="false"/>'
        f'<ScaleInformation><Root Value="0"/><Name Value="0"/></ScaleInformation>'
        f'<Notes>'
        f'<KeyTracks>{kt_xml}</KeyTracks>'
        f'<PerNoteEventStore><EventLists/></PerNoteEventStore>'
        f'<NoteProbabilityGroups/>'
        f'<ProbabilityGroupIdGenerator><NextId Value="1"/></ProbabilityGroupIdGenerator>'
        f'<NoteIdGenerator><NextId Value="{note_id}"/></NoteIdGenerator>'
        f'</Notes>'
        f'<BankSelectCoarse Value="-1"/><BankSelectFine Value="-1"/><ProgramChange Value="-1"/>'
        f'<NoteEditorFoldInZoom Value="-1"/><NoteEditorFoldInScroll Value="0"/>'
        f'<NoteEditorFoldOutZoom Value="867"/><NoteEditorFoldOutScroll Value="-373"/>'
        f'<NoteEditorFoldScaleZoom Value="-1"/><NoteEditorFoldScaleScroll Value="0"/>'
        f'<NoteSpellingPreference Value="0"/>'
        f'<AccidentalSpellingPreference Value="3"/>'
        f'<PreferFlatRootNote Value="false"/>'
        f'<ExpressionGrid><FixedNumerator Value="1"/><FixedDenominator Value="16"/>'
        f'<GridIntervalPixel Value="20"/><Ntoles Value="2"/><SnapToGrid Value="false"/><Fixed Value="false"/></ExpressionGrid>'
        f'</MidiClip>')


def sends_values(track: Track, n_returns: int):
    if n_returns == 0:
        return None
    vals = list(track.sends_db) + [-70.0] * (n_returns - len(track.sends_db))
    return [VOL_MIN if v <= -70.0 else min(db_to_lin(v), 1.0) for v in vals[:n_returns]]


def midi_track_xml(track: Track, track_id: int, aid: IDAlloc, n_returns: int) -> str:
    clips = sorted(track.clips, key=lambda c: c.start)
    for a, b in zip(clips, clips[1:]):
        if a.start + a.length > b.start + 1e-9:
            raise ValueError(f"overlapping clips on {track.name}: {a.name} / {b.name}")
    clip_xml = "".join(midi_clip_xml(c, i, track.color) for i, c in enumerate(clips))
    seq_p, mix_p, frz_p = aid.pointee(), aid.pointee(), aid.pointee()
    return (
        f'<MidiTrack Id="{track_id}" SelectedToolPanel="2" SelectedTransformationName="Arpeggiate" SelectedGeneratorName="Rhythm">'
        f'{xml_track_head(track.name, track.color)}'
        f'<TrackUnfolded Value="true"/>'
        f'<DevicesListWrapper LomId="0"/><ClipSlotsListWrapper LomId="0"/><ArrangementClipsListWrapper LomId="0"/><TakeLanesListWrapper LomId="0"/>'
        f'<ViewData Value="{{}}" /><TakeLanes><TakeLanes/><AreTakeLanesFolded Value="true"/></TakeLanes><LinkedTrackGroupId Value="-1"/>'
        f'<SavedPlayingSlot Value="-1"/><SavedPlayingOffset Value="0"/><Freeze Value="false"/><NeedArrangerRefreeze Value="true"/><PostProcessFreezeClips Value="0"/>'
        f'<DeviceChain>{xml_automation_lanes()}'
        f'<ClipEnvelopeChooserViewState><SelectedDevice Value="1"/><SelectedEnvelope Value="0"/><PreferModulationVisible Value="false"/></ClipEnvelopeChooserViewState>'
        f'{xml_routing_midi()}'
        f'{xml_mixer(aid, mix_p, db_to_lin(track.volume_db), track.pan, sends_values(track, n_returns), not track.muted)}'
        f'<MainSequencer>{xml_device_header(aid, seq_p)}<ClipSlotList>{xml_clip_slots()}</ClipSlotList>'
        f'<MonitoringEnum Value="1"/><KeepRecordMonitoringLatency Value="true"/>'
        f'<ClipTimeable><ArrangerAutomation><Events>{clip_xml}</Events>'
        f'<AutomationTransformViewState><IsTransformPending Value="false"/><TimeAndValueTransforms/></AutomationTransformViewState></ArrangerAutomation></ClipTimeable>'
        f'<Recorder><IsArmed Value="false"/><TakeCounter Value="0"/></Recorder>'
        f'{xml_midi_controllers(aid)}'
        f'</MainSequencer>'
        f'{xml_freeze_sequencer(aid, frz_p)}'
        f'<DeviceChain><Devices/><SignalModulations/></DeviceChain>'
        f'</DeviceChain>'
        f'<ReWireDeviceMidiTargetId Value="0"/><PitchbendRange Value="96"/><IsTuned Value="true"/><ControllerLayoutRemoteable Value="0"/>'
        f'<ControllerLayoutCustomization><PitchClassSource Value="0"/><OctaveSource Value="2"/><KeyNoteTarget Value="60"/><StepSize Value="1"/>'
        f'<OctaveEvery Value="12"/><AllowedKeys Value="0"/><FillerKeysMapTo Value="0"/></ControllerLayoutCustomization>'
        f'</MidiTrack>')


def audio_track_xml(track: Track, track_id: int, aid: IDAlloc, n_returns: int) -> str:
    """An empty audio track (no clips): the vocal is dropped in by hand in Live."""
    if track.clips:
        raise ValueError("audio clips are not written by this tool")
    mix_p, seq_p, frz_p = aid.pointee(), aid.pointee(), aid.pointee()
    return (
        f'<AudioTrack Id="{track_id}" SelectedToolPanel="3" SelectedTransformationName="" SelectedGeneratorName="">'
        f'{xml_track_head(track.name, track.color)}'
        f'<TrackUnfolded Value="true"/>'
        f'<DevicesListWrapper LomId="0"/><ClipSlotsListWrapper LomId="0"/><ArrangementClipsListWrapper LomId="0"/><TakeLanesListWrapper LomId="0"/>'
        f'<ViewData Value="{{}}" /><TakeLanes><TakeLanes/><AreTakeLanesFolded Value="true"/></TakeLanes><LinkedTrackGroupId Value="-1"/>'
        f'<SavedPlayingSlot Value="-1"/><SavedPlayingOffset Value="0"/><Freeze Value="false"/><NeedArrangerRefreeze Value="true"/><PostProcessFreezeClips Value="0"/>'
        f'<DeviceChain>{xml_automation_lanes()}'
        f'<ClipEnvelopeChooserViewState><SelectedDevice Value="1"/><SelectedEnvelope Value="2"/><PreferModulationVisible Value="false"/></ClipEnvelopeChooserViewState>'
        f'{xml_routing_audio()}{xml_mixer(aid, mix_p, db_to_lin(track.volume_db), track.pan, sends_values(track, n_returns))}'
        f'<MainSequencer>{xml_device_header(aid, seq_p)}<ClipSlotList>{xml_clip_slots()}</ClipSlotList><MonitoringEnum Value="2"/>'
        f'<KeepRecordMonitoringLatency Value="true"/><Sample><ArrangerAutomation><Events/>'
        f'<AutomationTransformViewState><IsTransformPending Value="false"/><TimeAndValueTransforms/></AutomationTransformViewState></ArrangerAutomation></Sample>'
        f'{xml_modulation_targets(aid)}{xml_sequencer_tail()}</MainSequencer>'
        f'{xml_freeze_sequencer(aid, frz_p)}'
        f'<DeviceChain><Devices/><SignalModulations/></DeviceChain></DeviceChain><IsTuned Value="true"/></AudioTrack>')


def return_track_xml(ret: ReturnTrack, track_id: int, aid: IDAlloc, n_returns: int) -> str:
    mix_p, frz_p = aid.pointee(), aid.pointee()
    return (
        f'<ReturnTrack Id="{track_id}" SelectedToolPanel="7" SelectedTransformationName="" SelectedGeneratorName="">'
        f'{xml_track_head(ret.name, ret.color)}'
        f'<TrackUnfolded Value="false"/>'
        f'<DevicesListWrapper LomId="0"/><ClipSlotsListWrapper LomId="0"/><ArrangementClipsListWrapper LomId="0"/><TakeLanesListWrapper LomId="0"/>'
        f'<ViewData Value="{{}}" /><TakeLanes><TakeLanes/><AreTakeLanesFolded Value="true"/></TakeLanes><LinkedTrackGroupId Value="-1"/>'
        f'<DeviceChain>{xml_automation_lanes()}'
        f'<ClipEnvelopeChooserViewState><SelectedDevice Value="0"/><SelectedEnvelope Value="0"/><PreferModulationVisible Value="false"/></ClipEnvelopeChooserViewState>'
        f'{xml_routing_audio()}{xml_mixer(aid, mix_p)}<DeviceChain><Devices/><SignalModulations/></DeviceChain>'
        f'{xml_freeze_sequencer(aid, frz_p, slots=0)}'
        f'</DeviceChain></ReturnTrack>')


def main_track_xml(tempo, aid):
    mix_p, tempo_a, tempo_m, ts_a = aid.pointee(), aid.next(), aid.next(), aid.next()
    env = '<AutomationTransformViewState><IsTransformPending Value="false"/><TimeAndValueTransforms/></AutomationTransformViewState>'
    return (
        f'<MainTrack SelectedToolPanel="7" SelectedTransformationName="" SelectedGeneratorName="">'
        f'<LomId Value="0"/><LomIdView Value="0"/><IsContentSelectedInDocument Value="false"/><PreferredContentViewMode Value="0"/>'
        f'<TrackDelay><Value Value="0"/><IsValueSampleBased Value="false"/></TrackDelay>'
        f'<Name><EffectiveName Value="Main"/><UserName Value=""/><Annotation Value=""/><MemorizedFirstClipName Value=""/></Name>'
        f'<Color Value="4"/>'
        f'<AutomationEnvelopes><Envelopes>'
        f'<AutomationEnvelope Id="0"><EnvelopeTarget><PointeeId Value="{ts_a}"/></EnvelopeTarget><Automation><Events><EnumEvent Id="0" Time="-63072000" Value="201"/></Events>{env}</Automation></AutomationEnvelope>'
        f'<AutomationEnvelope Id="1"><EnvelopeTarget><PointeeId Value="{tempo_a}"/></EnvelopeTarget><Automation><Events><FloatEvent Id="0" Time="-63072000" Value="{g(tempo)}"/></Events>{env}</Automation></AutomationEnvelope>'
        f'</Envelopes></AutomationEnvelopes>'
        f'<TrackGroupId Value="-1"/><TrackUnfolded Value="false"/>'
        f'<DevicesListWrapper LomId="0"/><ClipSlotsListWrapper LomId="0"/><ArrangementClipsListWrapper LomId="0"/><TakeLanesListWrapper LomId="0"/>'
        f'<ViewData Value="{{}}" /><TakeLanes><TakeLanes/><AreTakeLanesFolded Value="true"/></TakeLanes><LinkedTrackGroupId Value="-1"/>'
        f'<DeviceChain>'
        f'<AutomationLanes><AutomationLanes><AutomationLane Id="0"><SelectedDevice Value="1"/><SelectedEnvelope Value="4"/><IsContentSelectedInDocument Value="false"/><LaneHeight Value="85"/></AutomationLane></AutomationLanes><AreAdditionalAutomationLanesFolded Value="false"/></AutomationLanes>'
        f'<ClipEnvelopeChooserViewState><SelectedDevice Value="0"/><SelectedEnvelope Value="0"/><PreferModulationVisible Value="false"/></ClipEnvelopeChooserViewState>'
        f'{xml_routing_main()}'
        f'<Mixer>'
        f'<LomId Value="0"/><LomIdView Value="0"/><IsExpanded Value="true"/><BreakoutIsExpanded Value="false"/>{xml_on_bool(aid)}'
        f'<ModulationSourceCount Value="0"/><ParametersListWrapper LomId="0"/><Pointee Id="{mix_p}"/>'
        f'<LastSelectedTimeableIndex Value="4"/><LastSelectedClipEnvelopeIndex Value="0"/><LastPresetRef><Value/></LastPresetRef>'
        f'<LockedScripts/><IsFolded Value="false"/><ShouldShowPresetName Value="false"/><UserName Value=""/><Annotation Value=""/>'
        f'<SourceContext><Value/></SourceContext><MpePitchBendUsesTuning Value="true"/><ViewData Value="{{}}" />'
        f'<Sends/>{xml_speaker(aid)}<SoloSink Value="false"/><PanMode Value="0"/>'
        f'{xml_param("Pan", "0", "-1", "1", aid, True)}'
        f'{xml_param("SplitStereoPanL", "-1", "-1", "1", aid, True)}'
        f'{xml_param("SplitStereoPanR", "1", "-1", "1", aid, True)}'
        f'{xml_param("Volume", "1", str(VOL_MIN), str(VOL_MAX), aid, True)}'
        f'<ViewStateSessionTrackWidth Value="103"/>'
        f'<CrossFadeState><LomId Value="0"/><Manual Value="1"/><AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget><MidiControllerRange><Min Value="0"/><Max Value="2"/></MidiControllerRange></CrossFadeState>'
        f'<SendsListWrapper LomId="0"/>'
        f'<Tempo><LomId Value="0"/><Manual Value="{g(tempo)}"/><MidiControllerRange><Min Value="60"/><Max Value="200"/></MidiControllerRange><AutomationTarget Id="{tempo_a}"><LockEnvelope Value="0"/></AutomationTarget><ModulationTarget Id="{tempo_m}"><LockEnvelope Value="0"/></ModulationTarget></Tempo>'
        f'<TimeSignature><LomId Value="0"/><Manual Value="201"/><AutomationTarget Id="{ts_a}"><LockEnvelope Value="0"/></AutomationTarget><MidiControllerRange><Min Value="0"/><Max Value="494"/></MidiControllerRange></TimeSignature>'
        f'{xml_param("GlobalGrooveAmount", "0", "0", "131.25", aid, True)}'
        f'{xml_param("CrossFade", "0", "-1", "1", aid, True)}'
        f'<TempoAutomationViewBottom Value="60"/><TempoAutomationViewTop Value="200"/>'
        f'</Mixer>'
        f'<FreezeSequencer><AudioSequencer Id="0">'
        f'{xml_device_header(aid, aid.pointee())}<ClipSlotList>{xml_clip_slots()}</ClipSlotList><MonitoringEnum Value="1"/><KeepRecordMonitoringLatency Value="true"/>'
        f'<Sample><ArrangerAutomation><Events/>{env}</ArrangerAutomation></Sample>'
        f'{xml_modulation_targets(aid)}{xml_sequencer_tail()}'
        f'</AudioSequencer></FreezeSequencer>'
        f'<DeviceChain><Devices/><SignalModulations/></DeviceChain>'
        f'</DeviceChain>'
        f'</MainTrack>')


def prehear_track_xml(aid):
    mix_p = aid.pointee()
    return (
        f'<PreHearTrack SelectedToolPanel="7" SelectedTransformationName="" SelectedGeneratorName="">'
        f'<LomId Value="0"/><LomIdView Value="0"/><IsContentSelectedInDocument Value="false"/><PreferredContentViewMode Value="0"/>'
        f'<TrackDelay><Value Value="0"/><IsValueSampleBased Value="false"/></TrackDelay>'
        f'<Name><EffectiveName Value="0-Main"/><UserName Value=""/><Annotation Value=""/><MemorizedFirstClipName Value=""/></Name>'
        f'<Color Value="-1"/><AutomationEnvelopes><Envelopes/></AutomationEnvelopes><TrackGroupId Value="-1"/><TrackUnfolded Value="false"/>'
        f'<DevicesListWrapper LomId="0"/><ClipSlotsListWrapper LomId="0"/><ArrangementClipsListWrapper LomId="0"/><TakeLanesListWrapper LomId="0"/>'
        f'<ViewData Value="{{}}" /><TakeLanes><TakeLanes/><AreTakeLanesFolded Value="true"/></TakeLanes><LinkedTrackGroupId Value="-1"/>'
        f'<DeviceChain>'
        f'<AutomationLanes><AutomationLanes><AutomationLane Id="0"><SelectedDevice Value="0"/><SelectedEnvelope Value="0"/><IsContentSelectedInDocument Value="false"/><LaneHeight Value="85"/></AutomationLane></AutomationLanes><AreAdditionalAutomationLanesFolded Value="false"/></AutomationLanes>'
        f'<ClipEnvelopeChooserViewState><SelectedDevice Value="0"/><SelectedEnvelope Value="0"/><PreferModulationVisible Value="false"/></ClipEnvelopeChooserViewState>'
        f'{xml_routing_main()}'
        f'<Mixer>'
        f'<LomId Value="0"/><LomIdView Value="0"/><IsExpanded Value="true"/><BreakoutIsExpanded Value="false"/>{xml_on_bool(aid)}'
        f'<ModulationSourceCount Value="0"/><ParametersListWrapper LomId="0"/><Pointee Id="{mix_p}"/>'
        f'<LastSelectedTimeableIndex Value="0"/><LastSelectedClipEnvelopeIndex Value="0"/><LastPresetRef><Value/></LastPresetRef>'
        f'<LockedScripts/><IsFolded Value="false"/><ShouldShowPresetName Value="false"/><UserName Value=""/><Annotation Value=""/>'
        f'<SourceContext><Value/></SourceContext><MpePitchBendUsesTuning Value="true"/><ViewData Value="{{}}" />'
        f'<Sends/>{xml_speaker(aid)}<SoloSink Value="false"/><PanMode Value="0"/>'
        f'{xml_param("Pan", "0", "-1", "1", aid, True)}'
        f'{xml_param("SplitStereoPanL", "-1", "-1", "1", aid, True)}'
        f'{xml_param("SplitStereoPanR", "1", "-1", "1", aid, True)}'
        f'{xml_param("Volume", "0.5012149811", str(VOL_MIN), str(VOL_MAX), aid, True)}'
        f'<ViewStateSessionTrackWidth Value="74"/>'
        f'<CrossFadeState><LomId Value="0"/><Manual Value="1"/><AutomationTarget Id="{aid.next()}"><LockEnvelope Value="0"/></AutomationTarget><MidiControllerRange><Min Value="0"/><Max Value="2"/></MidiControllerRange></CrossFadeState>'
        f'<SendsListWrapper LomId="0"/>'
        f'</Mixer>'
        f'<DeviceChain><Devices/><SignalModulations/></DeviceChain>'
        f'</DeviceChain>'
        f'</PreHearTrack>')


def scenes_xml(tempo):
    return "<Scenes>" + "".join(
        f'<Scene Id="{i}"><FollowAction><FollowTime Value="4"/><IsLinked Value="true"/><LoopIterations Value="1"/><FollowActionA Value="4"/>'
        f'<FollowActionB Value="0"/><FollowChanceA Value="100"/><FollowChanceB Value="0"/><JumpIndexA Value="0"/><JumpIndexB Value="0"/>'
        f'<FollowActionEnabled Value="false"/></FollowAction><Name Value=""/><Annotation Value=""/><Color Value="-1"/><Tempo Value="{g(tempo)}"/>'
        f'<IsTempoEnabled Value="false"/><TimeSignatureId Value="201"/><IsTimeSignatureEnabled Value="false"/><LomId Value="0"/><ClipSlotsListWrapper LomId="0"/></Scene>'
        for i in range(N_SCENES)) + "</Scenes>"


def locators_xml(locators):
    if not locators:
        return "<Locators><Locators/></Locators>"
    return "<Locators><Locators>" + "".join(
        f'<Locator Id="{i}"><LomId Value="0"/><Time Value="{g(beat)}"/><Name Value="{esc(name)}"/><Annotation Value=""/><IsSongStart Value="false"/></Locator>'
        for i, (beat, name) in enumerate(locators)) + "</Locators></Locators>"


FOOTER = (
    '<Transport><PhaseNudgeTempo Value="10"/><LoopOn Value="false"/><LoopStart Value="0"/><LoopLength Value="__LOOPLEN__"/><LoopIsSongStart Value="false"/>'
    '<CurrentTime Value="0"/><PunchIn Value="false"/><PunchOut Value="false"/><MetronomeTickDuration Value="0"/><DrawMode Value="false"/></Transport>'
    '<SessionScrollPos X="0" Y="0"/><SelectedBreakpointValue Value="0"/><SignalModulations/><GlobalQuantisation Value="4"/><AutoQuantisation Value="0"/>'
    '<Grid><FixedNumerator Value="1"/><FixedDenominator Value="16"/><GridIntervalPixel Value="20"/><Ntoles Value="2"/><SnapToGrid Value="true"/><Fixed Value="false"/></Grid>'
    '<ScaleInformation><Root Value="0"/><Name Value="0"/></ScaleInformation><InKey Value="false"/><SmpteFormat Value="0"/>'
    '<TimeSelection><AnchorTime Value="0"/><OtherTime Value="0"/></TimeSelection>'
    '<SequencerNavigator><BeatTimeHelper><CurrentZoom Value="0.25"/></BeatTimeHelper><ScrollerPos X="0" Y="0"/><ClientSize X="828" Y="227"/></SequencerNavigator>'
    '<IsContentSplitterOpen Value="true"/><IsExpressionSplitterOpen Value="true"/>'
    '<ExpressionLanes><MidiEditorLaneModel Id="0"><Type Value="5"/><Size Value="41"/><IsMinimized Value="true"/></MidiEditorLaneModel>'
    '<MidiEditorLaneModel Id="1"><Type Value="0"/><Size Value="41"/><IsMinimized Value="false"/></MidiEditorLaneModel>'
    '<MidiEditorLaneModel Id="2"><Type Value="1"/><Size Value="41"/><IsMinimized Value="false"/></MidiEditorLaneModel>'
    '<MidiEditorLaneModel Id="3"><Type Value="2"/><Size Value="41"/><IsMinimized Value="true"/></MidiEditorLaneModel>'
    '<MidiEditorLaneModel Id="4"><Type Value="3"/><Size Value="41"/><IsMinimized Value="true"/></MidiEditorLaneModel></ExpressionLanes>'
    '<ContentLanes><MidiEditorLaneModel Id="0"><Type Value="2"/><Size Value="41"/><IsMinimized Value="false"/></MidiEditorLaneModel>'
    '<MidiEditorLaneModel Id="2"><Type Value="3"/><Size Value="25"/><IsMinimized Value="true"/></MidiEditorLaneModel>'
    '<MidiEditorLaneModel Id="1"><Type Value="4"/><Size Value="25"/><IsMinimized Value="true"/></MidiEditorLaneModel></ContentLanes>'
    '<ViewStateFxSlotCount Value="4"/><ViewStateSessionMixerVolumeSectionHeight Value="120"/><ViewStateArrangerMixerVolumeSectionHeight Value="120"/>'
    '<ShouldSceneTempoAndTimeSignatureBeVisible Value="false"/><WaveformVerticalZoomFactor Value="1"/><IsWaveformVerticalZoomActive Value="true"/>'
    '__LOCATORS__'
    '<DetailClipKeyMidis/><TracksListWrapper LomId="0"/><VisibleTracksListWrapper LomId="0"/><ReturnTracksListWrapper LomId="0"/><ScenesListWrapper LomId="0"/>'
    '<CuePointsListWrapper LomId="0"/><SelectedDocumentViewInMainWindow Value="0"/><Annotation Value=""/><SoloOrPflSavedValue Value="true"/><SoloInPlace Value="true"/>'
    '<CrossfadeCurve Value="2"/><LatencyCompensation Value="2"/><HighlightedTrackIndex Value="0"/>'
    '<GroovePool><LomId Value="0"/><Grooves/><DefaultGrooveId Value="-1"/><GroovesListWrapper LomId="0"/></GroovePool>'
    '<AutomationMode Value="false"/><SnapAutomationToGrid Value="true"/><ArrangementOverdub Value="false"/><ColorSequenceIndex Value="0"/>'
    '<AutoColorPickerForPlayerAndGroupTracks><NextColorIndex Value="0"/></AutoColorPickerForPlayerAndGroupTracks>'
    '<AutoColorPickerForReturnAndMainTracks><NextColorIndex Value="0"/></AutoColorPickerForReturnAndMainTracks><ViewData Value="{}"/>'
    '<ResetNonautomatedMidiControllersOnClipStarts Value="true"/><MidiFoldIn Value="false"/><MidiFoldMode Value="-99"/><MultiClipFocusMode Value="false"/>'
    '<MultiClipLoopBarHeight Value="0"/><MidiPrelisten Value="false"/><LinkedTrackGroups/><NoteSpellingPreference Value="0"/>'
    '<AccidentalSpellingPreference Value="3"/><PreferFlatRootNote Value="false"/><UseWarperLegacyHiQMode Value="false"/>'
    '<VideoWindowRect Top="-2147483648" Left="-2147483648" Bottom="-2147483648" Right="-2147483648"/><ShowVideoWindow Value="true"/><TuningSystems/>'
    '<TrackHeaderWidth Value="93"/><ViewStateMainWindowClipDetailOpen Value="true"/><ViewStateMainWindowHiddenOtherDocViewTypeClipDetailOpen Value="true"/>'
    '<ViewStateMainWindowHiddenOtherDocViewTypeDeviceDetailOpen Value="false"/><ViewStateMainWindowDeviceDetailOpen Value="false"/>'
    '<ViewStateSecondWindowClipDetailOpen Value="false"/><ViewStateSecondWindowDeviceDetailOpen Value="true"/>'
    '<ViewStates><MixerInArrangement Value="0"/><ArrangerMixerIO Value="1"/><ArrangerMixerSends Value="1"/><ArrangerMixerReturns Value="1"/>'
    '<ArrangerMixerVolume Value="1"/><ArrangerMixerTrackOptions Value="0"/><ArrangerMixerCrossFade Value="0"/><ArrangerMixerTrackPerformanceImpactMeter Value="0"/>'
    '<MixerInSession Value="1"/><SessionIO Value="1"/><SessionSends Value="1"/><SessionReturns Value="1"/><SessionVolume Value="1"/><SessionTrackOptions Value="0"/>'
    '<SessionCrossFade Value="0"/><SessionTrackPerformanceImpactMeter Value="0"/><SessionShowOverView Value="0"/>'
    '<ArrangerIO Value="1"/><ArrangerReturns Value="1"/><ArrangerVolume Value="1"/><ArrangerTrackOptions Value="0"/><ArrangerShowOverView Value="1"/></ViewStates>')


# ---------------------------------------------------------------- set
def max_id(root) -> int:
    m = 0
    for e in root.iter():
        for attr in ("Id",):
            v = e.attrib.get(attr)
            if v is not None:
                m = max(m, int(v))
        if e.tag == "PointeeId":
            m = max(m, int(e.attrib["Value"]))
    return m


def build_set_xml(tempo: float, tracks: list, returns: list, locators: list, length_beats: float, creator: str,
                  pointee_start: int | None = None) -> str:
    if not (60 <= tempo <= 200):
        raise ValueError("tempo outside 60-200")
    names = [t.name for t in tracks] + [r.name for r in returns]
    if len(set(names)) != len(names):
        raise ValueError("track names must be unique")
    aid = IDAlloc(1, pointee_start)
    n_ret = len(returns)
    parts = []
    tid = 10
    for t in tracks:
        if t.kind == "midi":
            parts.append(midi_track_xml(t, tid, aid, n_ret))
        elif t.kind == "audio":
            parts.append(audio_track_xml(t, tid, aid, n_ret))
        else:
            raise ValueError(t.kind)
        tid += 1
    for r in returns:
        parts.append(return_track_xml(r, tid, aid, n_ret))
        tid += 1
    main = main_track_xml(tempo, aid)
    prehear = prehear_track_xml(aid)
    sends_pre = ("<SendsPre>" + "".join(f'<SendPreBool Id="{i}" Value="false"/>' for i in range(n_ret)) + "</SendsPre>") if n_ret else "<SendsPre/>"
    footer = FOOTER.replace("__LOOPLEN__", g(length_beats)).replace("__LOCATORS__", locators_xml(locators))
    body = (f'<Tracks>{"".join(parts)}</Tracks>{main}{prehear}{sends_pre}{scenes_xml(tempo)}{footer}')
    probe = ET.fromstring(f"<LiveSet>{body}</LiveSet>")   # well-formed check and Id scan
    next_pointee = max(max_id(probe), aid._next, aid._pointee or 0) + 1
    return (f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<Ableton MajorVersion="5" MinorVersion="{MINOR_VERSION}" SchemaChangeCount="1" Creator="{esc(creator)}" Revision="">'
            f'<LiveSet><NextPointeeId Value="{next_pointee}"/><OverwriteProtectionNumber Value="3075"/><LomId Value="0"/><LomIdView Value="0"/>'
            f'{body}</LiveSet></Ableton>')


def write_set(path, **kw) -> str:
    """Write a gzip-compressed set to `path` (keywords as build_set_xml)."""
    xml = build_set_xml(**kw)
    ET.fromstring(xml)
    with gzip.open(path, "wb") as f:
        f.write(xml.encode("utf-8"))
    return xml
