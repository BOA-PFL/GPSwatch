# -*- coding: utf-8 -*-
"""
Created on Mon Dec 19 15:07:06 2022

@author: Eric.Honert

Notes:
    Top speed and average speed for each run of a snow collection, from
    RaceBox GPS csv exports.

    One file holds several runs. Each is found from the peak in the altitude
    trace, and measured over a fixed vertical descent from where the rider
    gets going, so that runs are compared over the same drop rather than the
    same time.

    The file's Run column is NOT used. It counts far more than runs - 3 to 21
    of them in files holding 1 to 3 runs - because it also increments on lift
    rides and stops. Checked across all 21 files of the 2024 Burton Wrap
    collection: it matched the run count in none of them.
"""
#______________________________________________________________________________
# Import selected libraries here

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import os

from GPSFunctions import (measureSampleRate, findRunTops, findRunStart,
                          findDescentWindow, askDataCheck,
                          loadProcessingDecisions, saveProcessingDecision)

#______________________________________________________________________________
# Define constants and options

# A peak must be above this to be the top of a run, which rejects the valley.
# Metres, as RaceBox reports altitude
minAltitude = 3100

# Two tops closer together than this are the same top [sec]
minGapSec = 200

# Speed that counts as under way, and how long to look for it after a top. The
# search widens to wideSec when the narrow window finds nothing, because a
# long wait at the top is ordinary
speedThresh = 20        # [kph]
searchSec = 20          # [sec]
wideSec = 200           # [sec]

# Runs are measured over this much vertical descent, capped in time so a run
# that never gets there does not run away
dropMetres = 100        # [m]
maxRunSec = 80          # [sec]

fPath = 'Z:/Testing Segments/SnowSports/Snowboard/2024/EH_Snowboard_BurtonWrap_Perf_Dec2024/RaceBoxGPS/'

# Outcomes files live in the same folder as the data they came from, and
# older ones are still there under their old names. Rather than excluding
# them one name at a time, a file is taken as data only when its name parses
# as Subject_Config_firstRun_lastRun - which the outcomes files do not. A file
# that does not parse is named below rather than skipped in silence
outfileName = '0_GPSOutcomes.csv'
entries = [fName for fName in os.listdir(fPath) if fName.endswith('.csv')]

save_on = 0             # 0 = no save, 1 = write the outcomes file

# 0 = no data check, nothing is asked or recorded
# 1 = ask only about runs with no recorded decision (the normal setting)
# 2 = re-review EVERY run, including ones previously rejected. Use after
#     changing processing, when earlier decisions may no longer hold
data_check = 1

# The decisions recorded by previous runs of this script, so a run already
# judged is not put up for review a second time
scriptName = 'SnowTest_RaceBox_GPS'
decisions = loadProcessingDecisions(fPath, scriptName)

#______________________________________________________________________________
# Preallocate variables
TopSpeed = []
AvgSpeed = []
sName = []
cName = []
TrialNo = []

#______________________________________________________________________________
# Index through the files
for ii in range(0,len(entries)):
    fName = entries[ii]
    print(fName)

    nameParts = fName.replace('.csv', '').split(sep = "_")

    if (len(nameParts) != 4 or nameParts[2].isdigit() == False
            or nameParts[3].isdigit() == False):
        print('   not a RaceBox data file, skipping: ' + fName)
        continue

    tmpSub = nameParts[0]
    tmpConf = nameParts[1]
    firstRun = int(nameParts[2])
    lastRun = int(nameParts[3])

    # The name says which runs the file holds, so it says how many to expect.
    # Detection finding a different number is the single most useful thing to
    # put in front of the reviewer, and it costs nothing to work out
    expectedRuns = lastRun - firstRun + 1

    # One decision per FILE. A file is a subject riding one configuration, and
    # that is the unit the reviewer is actually judging - asking separately
    # about each of its runs means answering the same question three times
    trialStem = fName.replace('.csv', '')

    priorDecision = decisions.get(trialStem, '')
    if priorDecision == 'bad' and data_check != 2:
        print('   Previously excluded, skipping: ' + trialStem)
        continue

    gpsfile = pd.read_csv(fPath + fName)

    # Measured, not assumed. Every window above is written in seconds and
    # needs this to become samples, and a unit configured at another rate
    # would silently change all of them
    freq = measureSampleRate(gpsfile.Time)

    # Find the top of each run
    peak_loc = findRunTops(gpsfile.Altitude, freq, minAltitude, minGapSec)
    print('   ' + str(len(peak_loc)) + ' runs found at ' +
          str(round(freq,1)) + ' Hz')

    # Every run in the file is detected first, so the check below can show
    # them all at once and be answered once
    runDetections = []

    for count, jj in enumerate(peak_loc):
        runNo = firstRun + count

        # Find where the rider gets going after the top
        start_ski = findRunStart(gpsfile.KPH, jj, freq, speedThresh,
                                 searchSec, wideSec)

        # A top the rider never gets going from is a lift ride or a stop that
        # looked like a summit, not a run. It is named and skipped rather than
        # raised on: finding one is ordinary in this data
        if start_ski == -1:
            print('   run ' + str(runNo) + ': never reached ' +
                  str(speedThresh) + ' kph, not a run, skipping')
            continue

        # The samples covering the measured descent
        ski_idx = findDescentWindow(gpsfile.Altitude, start_ski, freq,
                                    dropMetres, maxRunSec)

        if len(ski_idx) == 0:
            print('   run ' + str(runNo) + ': no descent after the start, '
                  'skipping')
            continue

        runDetections.append([runNo, start_ski, ski_idx])

    if len(runDetections) == 0:
        print('   no runs detected in this file, skipping')
        continue

    # Named, not acted on. A mismatch does not say which of the two is wrong -
    # the rider may have taken a warm-up lap, or a top may have been missed -
    # so it is put to the reviewer rather than resolved by the script
    countNote = str(len(runDetections)) + ' runs from ' + str(len(peak_loc)) + ' tops'

    if len(runDetections) != expectedRuns:
        countNote = countNote + ', NAME SAYS ' + str(expectedRuns)
        print('   CHECK: ' + str(len(runDetections)) + ' runs detected but '
              'the name says ' + str(expectedRuns) +
              ' - the run numbers below may not be the runs that were ridden')

    #__________________________________________________________________________
    # Visual data quality check
    #
    # Asked once for the whole file, showing every run it found, and placed
    # before the metrics are computed so a file rejected here does not first
    # pay for itself
    answer = True # Defaulting to true: in case data_check is 0

    if priorDecision == 'good' and data_check == 1:
        print('   Previously accepted, not asking again: ' + trialStem)
    elif data_check >= 1:
        plt.figure(103)
        plt.clf()
        plt.plot(gpsfile.Time, gpsfile.Altitude, color = '0.7',
                 label = 'altitude')
        plt.plot(gpsfile.Time[peak_loc], gpsfile.Altitude[peak_loc], 'kv',
                 label = 'run tops')

        for jj in range(len(runDetections)):
            [runNo, start_ski, ski_idx] = runDetections[jj]

            # Only the first of each gets a legend entry, so the legend does
            # not grow a line per run
            startLabel = '_nolegend_'
            descentLabel = '_nolegend_'
            if jj == 0:
                startLabel = 'run starts'
                descentLabel = 'measured descent'

            plt.plot(gpsfile.Time[start_ski], gpsfile.Altitude[start_ski],
                     'rx', markersize = 10, label = startLabel)
            plt.plot(gpsfile.Time[ski_idx], gpsfile.Altitude[ski_idx], 'b',
                     linewidth = 2, label = descentLabel)
            plt.text(gpsfile.Time[start_ski], gpsfile.Altitude[start_ski],
                     ' ' + str(runNo), fontsize = 9)

        plt.legend(fontsize = 8)
        plt.ylabel('Altitude [m]')
        plt.xlabel('Time [sec]')
        plt.title(trialStem + ': ' + countNote)
        plt.tight_layout()

        # Drawn before the dialog opens, so the window is not blank behind
        # the question
        plt.show(block = False)
        plt.pause(0.1)

        answer = askDataCheck()

        if answer == True:
            saveFolder = fPath + 'AltitudePlots'
            if os.path.exists(saveFolder) == False:
                os.mkdir(saveFolder)
            plt.savefig(saveFolder + '/' + trialStem + '.png')

        # Record the decision straight away, inside the loop, so a file that
        # fails later keeps every decision made so far
        if answer is not None and (priorDecision == '' or data_check == 2):
            if answer == False:
                saveProcessingDecision(fPath, scriptName, trialStem, 'bad',
                                       Subject=tmpSub, Config=tmpConf,
                                       reason='rejected at the run detection check')
            else:
                saveProcessingDecision(fPath, scriptName, trialStem, 'good',
                                       Subject=tmpSub, Config=tmpConf)

    # askDataCheck returns None when the dialog was closed rather than
    # answered. Nothing is recorded then, and the file is left for the next
    # pass rather than being written off on a kernel restart
    if answer == False:
        print('   Rejected at the data check: ' + trialStem)
        continue
    if answer is None:
        print('   Check was interrupted, nothing recorded: ' + trialStem)
        continue

    for jj in range(len(runDetections)):
        [runNo, start_ski, ski_idx] = runDetections[jj]

        TopSpeed.append(max(gpsfile.KPH[ski_idx]))
        AvgSpeed.append(np.mean(gpsfile.KPH[ski_idx]))
        sName.append(tmpSub)
        cName.append(tmpConf)
        TrialNo.append(runNo)

#______________________________________________________________________________
# Save
#
# Order and trialNo hold the same number. The run number IS the order the runs
# were ridden in, and Order is the name every other PFL export uses, but
# trialNo is what the existing analyses of this collection read, so both are
# written rather than breaking them
outcomes = pd.DataFrame({'Subject':list(sName), 'Config':list(cName),
                         'Order':list(TrialNo), 'trialNo':list(TrialNo),
                         'TopSpeed':list(TopSpeed), 'AvgSpeed':list(AvgSpeed)})

if save_on == 1 and data_check < 2:
    # Note: written fresh each run, never appended. The previous version
    # appended whenever the file already existed, so every re-run added a
    # second copy of every row it had written before.
    outcomes.to_csv(fPath + outfileName, header=True, index = False)
