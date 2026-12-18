# -*- coding: utf-8 -*-
"""
Shared functions for GPS-based analyses. These functions are used across
multiple GPS processing scripts.

The processing decision functions below - loadProcessingDecisions,
saveProcessingDecision and askDataCheck - are byte-identical copies of the
ones in IMU_BOA/IMUFunctions.py and XSENSOR/XSENSORFunctions.py. The repos do
not share a package, so each carries its own copy; if one of them changes,
change all three together or they stop agreeing about what a decision file
looks like.

@author: Eric.Honert
"""

import os
from datetime import datetime
import pandas as pd
import numpy as np
import scipy.signal as sig
import matplotlib.pyplot as plt
from fitparse import FitFile


def measureSampleRate(t):
    """
    Measure the sample rate from the time column instead of assuming it.

    Every window in a GPS script - how far to search for the start of a run,
    how long a descent lasts - is naturally written in seconds, but find_peaks
    and array slicing want samples. Converting between them needs the rate,
    and the rate is a property of the recording, not of the script. The
    RaceBox files from the 2024 snowboard collection all run at 25 Hz, but
    that is something this function reports rather than something a script
    should take on faith: a unit configured differently, or a different
    device entirely, changes every one of those windows silently.

    Parameters
    ----------
    t : numpy array or pandas Series
        Time column, in seconds

    Returns
    -------
    freq : float
        Sample rate in Hz, from the median sample interval. The median rather
        than the mean, so a single dropped sample or a pause does not move it

    """
    t = np.asarray(t, dtype = float)
    dt = np.median(np.diff(t))

    if dt <= 0:
        raise ValueError('The time column does not increase, so no sample '
                         'rate can be measured from it')

    freq = 1.0/dt

    return(freq)


def findRunTops(altitude, freq, minAltitude, minGapSec):
    """
    Find the top of each run from the altitude trace.

    A day of laps is a sawtooth: carried up, ride down. The tops are the peaks
    of that sawtooth, and everything of interest happens just after one.

    The spacing between tops is given in SECONDS, not samples. The same run
    separation means a different number of samples on a device that records at
    another rate, and a separation in samples is the kind of thing that keeps
    working and quietly stops meaning what it did.

    Parameters
    ----------
    altitude : numpy array or pandas Series
        Altitude trace, in the units the device reports (metres for RaceBox)
    freq : float
        Sample rate in Hz, from measureSampleRate
    minAltitude : float
        A peak must be above this to count, which rejects the valley
    minGapSec : float
        Minimum seconds between two tops

    Returns
    -------
    topIdx : numpy array of int
        Index of the top of each run, in order

    """
    gapSamples = int(minGapSec*freq)
    [topIdx, topProps] = sig.find_peaks(altitude, height = minAltitude,
                                        distance = gapSamples)

    return(topIdx)


def findRunStart(speed, topIdx, freq, speedThresh, searchSec, wideSec):
    """
    Find where the rider gets going after the top of a run.

    There is a gap between reaching the top and starting down it - unloading,
    strapping in, waiting for the group. The run starts when the speed first
    passes a threshold, searched forward from the top.

    The search widens once before giving up, which is what the original script
    did: a long wait at the top is ordinary, and the narrow window is there so
    that a top followed immediately by a lift ride does not match something
    minutes away.

    Parameters
    ----------
    speed : numpy array or pandas Series
        Speed trace, in the units the threshold is given in (KPH for RaceBox)
    topIdx : int
        Index of the top of this run
    freq : float
        Sample rate in Hz, from measureSampleRate
    speedThresh : float
        Speed that counts as under way
    searchSec : float
        Seconds after the top to look in first
    wideSec : float
        Seconds to widen to when the narrow window finds nothing

    Returns
    -------
    startIdx : int
        Index where the speed first passes the threshold, or -1 when it never
        does within wideSec. -1 rather than an exception: a top that is not
        really a run is an ordinary thing to find in this data, and the caller
        should say so and carry on rather than lose the whole file

    """
    speed = np.asarray(speed, dtype = float)

    for windowSec in [searchSec, wideSec]:
        windowEnd = topIdx + int(windowSec*freq)
        if windowEnd > len(speed):
            windowEnd = len(speed)

        window = speed[topIdx:windowEnd]
        overThresh = np.where(window > speedThresh)[0]

        if len(overThresh) > 0:
            startIdx = int(overThresh[0]) + topIdx
            return(startIdx)

    startIdx = -1

    return(startIdx)


def findDescentWindow(altitude, startIdx, freq, dropMetres, maxSec):
    """
    The samples covering a fixed amount of vertical descent from a run start.

    Runs are compared over the same vertical drop rather than the same time or
    the same distance, so that a rider who stops halfway is not averaged
    against one who did not, and so a long run and a short one contribute
    comparable pieces.

    The window ends at the FIRST sample past the drop, not at the last sample
    anywhere in the file that is still above it. Those differ whenever the
    altitude rises again later in the recording - on the next lift ride, for
    instance - and the second reading would then pull samples from the ride up
    into a run's speed average.

    Parameters
    ----------
    altitude : numpy array or pandas Series
        Altitude trace
    startIdx : int
        Index the run starts at, from findRunStart
    freq : float
        Sample rate in Hz, from measureSampleRate
    dropMetres : float
        Vertical descent the window covers
    maxSec : float
        Longest the window may run, whether or not the drop is reached

    Returns
    -------
    runIdx : numpy array of int
        Sample indices of the window, empty when startIdx is past the end

    """
    altitude = np.asarray(altitude, dtype = float)

    windowEnd = startIdx + int(maxSec*freq)
    if windowEnd > len(altitude):
        windowEnd = len(altitude)

    if startIdx >= len(altitude):
        return(np.array([], dtype = int))

    segment = altitude[startIdx:windowEnd]
    dropped = segment - altitude[startIdx]

    # First sample that has given up the full drop. searchsorted needs an
    # increasing array, and this one decreases, so the sign is flipped
    belowDrop = np.where(dropped <= -dropMetres)[0]

    if len(belowDrop) > 0:
        stopAt = int(belowDrop[0])
    else:
        stopAt = len(segment)

    runIdx = np.arange(startIdx, startIdx + stopAt)

    return(runIdx)


def readFitFile(filePath):
    """
    Read a .fit file into a dataframe, one row per record message.

    Parameters
    ----------
    filePath : string
        Full path to the .fit file

    Returns
    -------
    df : pandas dataframe
        One row per record, one column per field the watch wrote. Which
        columns exist depends on what the watch was paired with: a unit
        recording GPS only has no heart_rate or power

    """
    fitfile = FitFile(filePath)

    workout = []
    for record in fitfile.get_messages('record'):
        r = {}
        for record_data in record:
            r[record_data.name] = record_data.value
        workout.append(r)

    df = pd.DataFrame(workout)

    return(df)


def findWatchPauses(timestamps, minPauseSec):
    """
    Find where the watch was paused and restarted, which separates the laps.

    The runner does several laps of the same trail and the watch is paused
    between them. That pause is a gap in the timestamps far longer than the
    recording interval, so the laps can be recovered without the watch having
    written lap markers.

    Parameters
    ----------
    timestamps : pandas Series of datetime
        The timestamp column of the record dataframe
    minPauseSec : float
        A gap longer than this is taken to be a pause between laps

    Returns
    -------
    splits : numpy array of int
        Index of the last sample before each pause. There is one fewer of
        these than there are laps

    """
    watch_time = np.array([datetime.timestamp(ts) for ts in timestamps])
    watch_time = watch_time - watch_time[0]

    gaps = np.diff(watch_time)
    [splits] = np.where(gaps > minPauseSec)

    return(splits)


def lapToIndices(df, splits, lapNo):
    """
    The slice of the record dataframe belonging to one lap.

    Parameters
    ----------
    df : pandas dataframe
        The whole file, from readFitFile
    splits : numpy array of int
        Pause locations, from findWatchPauses
    lapNo : int
        Which lap, counted from 0

    Returns
    -------
    subdf : pandas dataframe
        That lap only, with the index reset so it starts at 0. Reset on
        purpose, so that anything derived from it is in the lap's own frame -
        an index taken from the whole file means something different here

    """
    if lapNo == 0:
        subdf = df.iloc[0:splits[lapNo]+1, :]
    elif lapNo == len(splits):
        subdf = df.iloc[splits[lapNo-1]+2:, :]
    else:
        subdf = df.iloc[splits[lapNo-1]+2:splits[lapNo]+1, :]

    subdf = subdf.reset_index(drop = True)

    return(subdf)


def findMovingStart(cadence):
    """
    The last sample before the runner starts moving, in the frame given.

    Watches are started before the runner is, so the first samples of a lap
    are a person standing still. This finds the sample before cadence first
    appears, which is where timing should start from.

    The result is clamped at zero. On a lap the watch began recording after
    the runner was already moving, cadence is non-zero at the first sample and
    the sample before it does not exist; that happens on 9 of the 30 laps in
    the May 2023 trail collection, and an unclamped -1 would index the END of
    the lap rather than the start of it.

    Parameters
    ----------
    cadence : pandas Series
        The cadence column, of the SAME frame the result will index into -
        a lap's cadence for a lap index, the whole file's for a file index

    Returns
    -------
    startIdx : int
        Index to start timing from, never below zero

    """
    [moving] = np.where(cadence > 0)

    if len(moving) == 0:
        return(0)

    startIdx = int(moving[0]) - 1

    if startIdx < 0:
        startIdx = 0

    return(startIdx)


def semicirclesToDegrees(semicircles):
    """
    Convert a watch's position values from semicircles to degrees.

    Garmin fit files record latitude and longitude as semicircles, a signed
    32 bit integer covering the full circle, so a raw value looks like
    473300000 rather than 39.93. Degrees are what anyone reading a plot or
    checking a point against a map expects.

    Parameters
    ----------
    semicircles : numpy array or pandas Series
        Position values as the fit file records them

    Returns
    -------
    degrees : same type as the input
        The same positions in degrees

    """
    degrees = semicircles*(180.0/(2**31))

    return(degrees)


def plotTrailSegments(lapResults, lapLabels, figNum = 104, figTitle = ''):
    """
    Draw every lap of a trail file so its segmentation can be judged at once.

    Two rows by however many laps there are. The top row is altitude against
    time, which shows whether the climb and descent landed where the segment
    boundaries say they did. The bottom row is the path itself, longitude
    against latitude, with the three segments picked out in the same colours,
    which shows whether the boundaries sit at the right PLACE on the trail -
    something the altitude trace alone cannot tell you.

    The number of columns follows the number of laps rather than being fixed
    at three, because other studies on this trail run four.

    Parameters
    ----------
    lapResults : list
        One entry per lap, each [subdf, idx_start_trial, idx_end_s1,
        idx_end_s2, idx_end_s3]
    lapLabels : list of string
        A label per lap for its column title, usually the configuration
    figNum : int, optional
        Figure number to draw into. The default is 104
    figTitle : string, optional
        Title across the whole figure, usually the file name

    Returns
    -------
    None

    """
    nLaps = len(lapResults)

    # Altitude lives under its own name in every file. enhanced_altitude
    # exists too, but it comes back as a TUPLE rather than a number in the
    # three GPSonly files of the May 2023 collection, so it is not used
    segColours = ['tab:blue', 'tab:purple', 'tab:red']
    segNames = ['S1 uphill', 'S2 flat', 'S3 downhill']

    plt.figure(figNum, figsize = (4.5*nLaps, 7))
    plt.clf()

    for jj in range(nLaps):
        [subdf, idx_start_trial, idx_end_s1, idx_end_s2,
         idx_end_s3] = lapResults[jj]

        lapTime = subdf.timestamp - subdf.timestamp[0]
        lapTime = lapTime.dt.total_seconds()

        bounds = [idx_start_trial, idx_end_s1, idx_end_s2, idx_end_s3]

        #______________________________________________________________________
        # Top row: altitude against time
        plt.subplot(2, nLaps, jj+1)
        plt.plot(lapTime, subdf.altitude, color = '0.85')

        for kk in range(3):
            segIdx = range(bounds[kk], bounds[kk+1]+1)
            plt.plot(lapTime[segIdx], subdf.altitude[segIdx],
                     color = segColours[kk], linewidth = 2,
                     label = segNames[kk])

        plt.axvline(lapTime[idx_start_trial], color = 'g', linestyle = '--',
                    label = 'start')
        plt.xlabel('Time [sec]')
        plt.title('Lap ' + str(jj+1) + ': ' + str(lapLabels[jj]))

        if jj == 0:
            plt.ylabel('Altitude [m]')
            plt.legend(fontsize = 7)

        #______________________________________________________________________
        # Bottom row: the path on the ground, latitude across and longitude
        # up. In degrees rather than the semicircles the watch records, so a
        # point can be read off and checked against a map
        plt.subplot(2, nLaps, nLaps+jj+1)
        posLat = semicirclesToDegrees(subdf.position_lat)
        posLong = semicirclesToDegrees(subdf.position_long)

        plt.plot(posLat, posLong, color = '0.85')

        for kk in range(3):
            segIdx = range(bounds[kk], bounds[kk+1]+1)
            plt.plot(posLat[segIdx], posLong[segIdx],
                     color = segColours[kk], linewidth = 2)

        plt.plot(posLat[idx_start_trial], posLong[idx_start_trial],
                 'g^', markersize = 8, label = 'start (S1 begins)')
        plt.plot(posLat[idx_end_s3], posLong[idx_end_s3],
                 'ks', markersize = 6, label = 'finish (S3 ends)')
        plt.xlabel('Latitude [deg]')

        # Latitude descending left to right, so the trail is drawn the way it
        # is read on the hill rather than the way the numbers happen to sort
        plt.gca().invert_xaxis()

        # Equal aspect, so the trail is the shape it really is rather than a
        # shape the window happened to give it
        plt.gca().set_aspect('equal', adjustable = 'datalim')
        plt.ticklabel_format(useOffset = False, style = 'plain')
        plt.xticks(rotation = 30, fontsize = 7)
        plt.yticks(fontsize = 7)

        if jj == 0:
            plt.ylabel('Longitude [deg]')
            plt.legend(fontsize = 7)

    plt.suptitle(figTitle)
    plt.tight_layout()


def loadProcessingDecisions(fPath, scriptName):
    """
    Load the data-quality decisions recorded by previous runs of this script.

    Decisions live in 0_ProcessingDecisions_<scriptName>.csv beside the data.
    The name carries the script because one data folder is often read by
    several scripts, and they do not judge the same thing - a trial that is
    unusable for one analysis can be perfectly good for another. A shared file
    would let one script's rejection silently govern the rest.

    The file is append-only: correcting a decision means adding a later row for
    the same file rather than editing the original, so the record of what was
    judged and when is preserved. The most recent row for a file is the one
    that counts.

    Reading these back is what stops a trial being judged a second time. A file
    already marked good is processed without the dialog box appearing again.

    Rejected files are left where they are. Nothing is moved out of the folder,
    so a rejected trial can still be opened and looked at; it is this record,
    not the folder, that decides what gets processed.

    Parameters
    ----------
    fPath : str
        Path to the folder holding the data and the decision file
    scriptName : str
        Short name of the calling script, set as a constant at the top of it

    Returns
    -------
    decisions : dict
        File name -> 'good' or 'bad'. Empty if nothing has been decided yet.

    """
    decisionFile = fPath + '0_ProcessingDecisions_' + scriptName + '.csv'
    if os.path.exists(decisionFile) == False:
        return {}

    dat = pd.read_csv(decisionFile)

    # The latest row for a file wins. Sort on the parsed timestamp, not on the
    # raw text: opening this file in Excel to correct a decision rewrites every
    # timestamp into the local format, and sorting those as text puts 9:52
    # after 10:15 because the hour has no leading zero. A row whose timestamp
    # will not parse at all is taken as the newest, since that is almost always
    # someone having typed a correction in by hand.
    stamps = pd.to_datetime(dat['Timestamp'], errors='coerce', format='mixed')
    dat['SortStamp'] = stamps
    dat_sorted = dat.sort_values('SortStamp', kind='stable', na_position='last')
    latest = dat_sorted.drop_duplicates(subset='FileName', keep='last')

    # Preallocate
    decisions = {}
    for ii in range(len(latest)):
        fName = latest['FileName'].iloc[ii]
        decisions[fName] = latest['Decision'].iloc[ii]

    return decisions

def saveProcessingDecision(fPath, scriptName, fName, decision, Subject='', Config='', reason=''):
    """
    Append one data-quality decision to this script's decision file.

    Call this inside the processing loop, immediately after the decision is
    made, so that a run which fails part way through still keeps every decision
    taken up to that point.

    Note: this appends on purpose, and is the one place in these scripts where
    appending is correct. The file is a decision history that must never be
    overwritten. Data outputs are a different matter - those are written fresh
    each run, because appending to them produces duplicate rows.

    Parameters
    ----------
    fPath : str
        Path to the folder holding the data
    scriptName : str
        Short name of the calling script, matching loadProcessingDecisions
    fName : str
        Name of the file the decision applies to. For IMU trials this is the
        low-g file, since that is what the processing loops index through.
    decision : str
        'good' or 'bad'
    Subject : str
        Subject name, for reading the file by eye
    Config : str
        Configuration, for reading the file by eye
    reason : str
        Free text. Worth filling in when a trial is rejected.

    Returns
    -------
    None

    """
    decisionFile = fPath + '0_ProcessingDecisions_' + scriptName + '.csv'
    stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    row = pd.DataFrame({'Timestamp':[stamp], 'FileName':[fName],
                        'Subject':[Subject], 'Config':[Config],
                        'Decision':[decision], 'Reason':[reason]})

    # Only write the header when the file is being created
    writeHeader = os.path.exists(decisionFile) == False
    row.to_csv(decisionFile, mode='a', header=writeHeader, index=False)

def askDataCheck(question='Is data clean?', title='Data check'):
    """
    Ask whether a trial's data is clean, telling a real answer apart from an
    interrupted one.

    messagebox.askyesno cannot do this. It returns False both when the
    reviewer presses No and when the dialog is destroyed without being
    answered - restarting the kernel part way through a data check, for
    instance - so an interruption was recorded as a rejection and the trial
    stayed excluded on every later run. askyesnocancel is no help: it returns
    False on destroy as well, not None (measured 2026-12-09).

    So the dialog is built here rather than taken from messagebox. The result
    is set only inside a button callback, which means anything else that ends
    the dialog - the window's X, a kernel restart, the process dying - leaves
    it unset, and the caller is told that nothing was decided.

    Parameters
    ----------
    question : str
        The question to put to the reviewer.
        Ex: 'Is data clean?'
    title : str
        Title for the dialog window.
        Ex: 'Data check'

    Returns
    -------
    answer : bool or None
        True if the reviewer accepted the trial, False if they rejected it,
        None if the question was never answered. NEVER record a decision when
        it is None. Tests of the form `answer == True` and `answer == False`
        are both False for None, so an unanswered trial falls through to the
        next run untouched.

    """
    # Imported here rather than at the top of the module: these function
    # files are imported by scripts that may run without a display, and a
    # missing tk should not stop them loading.
    import tkinter as tk

    # The answer lives in a container rather than a plain name so the button
    # callbacks can set it. Its ABSENCE is the signal that nothing was
    # decided, which is why nothing pre-seeds it with a default
    holder = {}

    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    root.attributes('-topmost', True)

    def pressedYes():
        """Yes: the reviewer accepts the trial."""
        holder['answer'] = True
        root.quit()

    def pressedNo():
        """No: the reviewer rejects the trial."""
        holder['answer'] = False
        root.quit()

    # Closing the window is deliberately NOT an answer. This handler leaves
    # holder alone, so the caller gets None and records nothing
    root.protocol('WM_DELETE_WINDOW', root.quit)

    prompt = tk.Label(root, text=question, padx=30, pady=20)
    prompt.pack()

    buttonRow = tk.Frame(root)
    buttonRow.pack(pady=(0, 15))

    yesButton = tk.Button(buttonRow, text='Yes', width=10, command=pressedYes)
    yesButton.pack(side='left', padx=10)

    noButton = tk.Button(buttonRow, text='No', width=10, command=pressedNo)
    noButton.pack(side='left', padx=10)

    root.lift()
    root.mainloop()

    # mainloop has returned, either from a button or because the window went
    # away. quit only leaves the loop, so the window is destroyed here. It may
    # already be gone, which is not an error worth stopping the run for
    try:
        root.destroy()
    except Exception:
        pass

    answer = holder.get('answer', None)

    if answer is None:
        print('Data check was not answered - no decision recorded')

    return answer
