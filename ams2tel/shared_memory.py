"""Automobilista 2 shared memory ("Project CARS 2" mode), version 14.

Mirrors Support/SharedMemory/.../SharedMemory.h shipped with the game, field for
field. ctypes uses the same native alignment as the C++ compiler.
"""
import ctypes as C
from ctypes import wintypes

VERSION = 14
MAP_NAME = "$pcars2$"
GAME_PLAYING = 2
GAME_MENU_TIME_TICKING = 4      # menu open online: the car keeps driving
GAME_RESTARTING = 5
SESSION_RACE = 5
RACE_NOT_STARTED, RACE_RACING, RACE_FINISHED = 1, 2, 3
DRS_INSTALLED, DRS_ACTIVE = 1, 16

_F, _I, _U, _B = C.c_float, C.c_int, C.c_uint, C.c_bool
_STR = C.c_char * 64
_V = _F * 3   # vector
_T = _F * 4   # per tyre
_N = 64       # max participants


def _fields(ctype, names):
    return [(n, ctype) for n in names.split()]


class ParticipantInfo(C.Structure):
    _fields_ = [
        ("mIsActive", _B), ("mName", _STR), ("mWorldPosition", _V),
        ("mCurrentLapDistance", _F), ("mRacePosition", _U),
        ("mLapsCompleted", _U), ("mCurrentLap", _U), ("mCurrentSector", _I),
    ]


class SharedMemory(C.Structure):
    _fields_ = (
        _fields(_U, "mVersion mBuildVersionNumber mGameState mSessionState mRaceState")
        + _fields(_I, "mViewedParticipantIndex mNumParticipants")
        + [("mParticipantInfo", ParticipantInfo * _N)]
        + _fields(_F, "mUnfilteredThrottle mUnfilteredBrake mUnfilteredSteering mUnfilteredClutch")
        + _fields(_STR, "mCarName mCarClassName")
        + [("mLapsInEvent", _U), ("mTrackLocation", _STR), ("mTrackVariation", _STR),
           ("mTrackLength", _F), ("mNumSectors", _I), ("mLapInvalidated", _B)]
        + _fields(_F, """mBestLapTime mLastLapTime mCurrentTime mSplitTimeAhead
            mSplitTimeBehind mSplitTime mEventTimeRemaining mPersonalFastestLapTime
            mWorldFastestLapTime mCurrentSector1Time mCurrentSector2Time
            mCurrentSector3Time mFastestSector1Time mFastestSector2Time
            mFastestSector3Time mPersonalFastestSector1Time mPersonalFastestSector2Time
            mPersonalFastestSector3Time mWorldFastestSector1Time
            mWorldFastestSector2Time mWorldFastestSector3Time""")
        + _fields(_U, """mHighestFlagColour mHighestFlagReason mPitMode mPitSchedule
            mCarFlags""")
        + _fields(_F, """mOilTempCelsius mOilPressureKPa mWaterTempCelsius
            mWaterPressureKPa mFuelPressureKPa mFuelLevel mFuelCapacity mSpeed mRpm
            mMaxRPM mBrake mThrottle mClutch mSteering""")
        + [("mGear", _I), ("mNumGears", _I), ("mOdometerKM", _F),
           ("mAntiLockActive", _B), ("mLastOpponentCollisionIndex", _I),
           ("mLastOpponentCollisionMagnitude", _F), ("mBoostActive", _B),
           ("mBoostAmount", _F)]
        + _fields(_V, """mOrientation mLocalVelocity mWorldVelocity mAngularVelocity
            mLocalAcceleration mWorldAcceleration mExtentsCentre""")
        + _fields(_U * 4, "mTyreFlags mTerrain")
        + _fields(_T, """mTyreY mTyreRPS mTyreSlipSpeed mTyreTemp mTyreGrip
            mTyreHeightAboveGround mTyreLateralStiffness mTyreWear mBrakeDamage
            mSuspensionDamage mBrakeTempCelsius mTyreTreadTemp mTyreLayerTemp
            mTyreCarcassTemp mTyreRimTemp mTyreInternalAirTemp""")
        + [("mCrashState", _U)]
        + _fields(_F, """mAeroDamage mEngineDamage mAmbientTemperature
            mTrackTemperature mRainDensity mWindSpeed mWindDirectionX
            mWindDirectionY mCloudBrightness""")
        + [("mSequenceNumber", _U)]
        + _fields(_T, """mWheelLocalPositionY mSuspensionTravel mSuspensionVelocity
            mAirPressure""")
        + [("mEngineSpeed", _F), ("mEngineTorque", _F), ("mWings", _F * 2),
           ("mHandBrake", _F)]
        + _fields(_F * _N, """mCurrentSector1Times mCurrentSector2Times
            mCurrentSector3Times mFastestSector1Times mFastestSector2Times
            mFastestSector3Times mFastestLapTimes mLastLapTimes""")
        + [("mLapsInvalidated", _B * _N), ("mRaceStates", _U * _N),
           ("mPitModes", _U * _N), ("mOrientations", _V * _N), ("mSpeeds", _F * _N),
           ("mCarNames", _STR * _N), ("mCarClassNames", _STR * _N),
           ("mEnforcedPitStopLap", _I), ("mTranslatedTrackLocation", _STR),
           ("mTranslatedTrackVariation", _STR), ("mBrakeBias", _F),
           ("mTurboBoostPressure", _F), ("mTyreCompound", (C.c_char * 40) * 4)]
        + _fields(_U * _N, """mPitSchedules mHighestFlagColours mHighestFlagReasons
            mNationalities""")
        + [("mSnowDensity", _F), ("mSessionDuration", _F),
           ("mSessionAdditionalLaps", _I)]
        + _fields(_T, "mTyreTempLeft mTyreTempCenter mTyreTempRight")
        + [("mDrsState", _U), ("mRideHeight", _T), ("mJoyPad0", _U), ("mDPad", _U),
           ("mAntiLockSetting", _I), ("mTractionControlSetting", _I),
           ("mErsDeploymentMode", _I), ("mErsAutoModeEnabled", _B),
           ("mClutchTemp", _F), ("mClutchWear", _F), ("mClutchOverheated", _B),
           ("mClutchSlipping", _B), ("mYellowFlagState", _I),
           ("mSessionIsPrivate", _B), ("mLaunchStage", _I)]
    )


class Reader:
    """Read-only view of the game's memory. Never creates the mapping itself."""

    _SEQ = SharedMemory.mSequenceNumber.offset

    def __init__(self, name=MAP_NAME):
        self.name = name
        self._k32 = C.WinDLL("kernel32", use_last_error=True)
        self._k32.OpenFileMappingW.restype = wintypes.HANDLE
        self._k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self._k32.MapViewOfFile.restype = C.c_void_p
        self._k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                            wintypes.DWORD, wintypes.DWORD, C.c_size_t]
        self._k32.UnmapViewOfFile.argtypes = [C.c_void_p]
        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._handle = self._view = None

    def open(self):
        if self._view:
            return True
        FILE_MAP_READ = 4
        handle = self._k32.OpenFileMappingW(FILE_MAP_READ, False, self.name)
        if not handle:
            return False
        view = self._k32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, C.sizeof(SharedMemory))
        if not view:
            self._k32.CloseHandle(handle)
            return False
        self._handle, self._view = handle, view
        return True

    def read(self):
        """A consistent copy of the structure, or None if the game was mid-write."""
        if not self.open():
            return None
        seq = C.c_uint.from_address(self._view + self._SEQ)
        for _ in range(20):
            before = seq.value
            if before % 2:
                continue
            copy = SharedMemory()
            C.memmove(C.byref(copy), self._view, C.sizeof(SharedMemory))
            if seq.value == before:
                return copy
        return None

    def close(self):
        if self._view:
            self._k32.UnmapViewOfFile(self._view)
            self._k32.CloseHandle(self._handle)
            self._handle = self._view = None
