# -*- coding: utf-8 -*-
"""
Created on Thu Feb 10 06:21:37 2022

@author: Eric.Honert

Notes:
    Splits each lap of a continuous trail run into three segments - uphill,
    flat-ish, downhill - and reports the time, average speed, average heart
    rate and average power of each, plus the overall time.

    One .fit file is one subject. The watch is paused between laps, so the
    laps are recovered from the gaps in the timestamps rather than from lap
    markers.

    The segment boundaries come from the latitude extremes of the trail: the
    uphill ends at its southernmost point and the flat section at its
    northernmost. That makes this script specific to the trail it was written
    for, and topOfTrailLong below is specific to it as well.

    Recording interval is NOT one sample per second, whatever the watches
    mostly do. Measured across this collection: nine files sit at a 1 s median
    with occasional gaps to 24 s, and DanielFeeney_GPSonly.fit has a 6 s
    median and gaps to 39 s. Anything counted in samples therefore means a
    different amount of time in different files, which is why the segment
    boundaries below are all found from the data and timed from the
    timestamps.
"""
#______________________________________________________________________________
# Import selected libraries here
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import os

from GPSFunctions import (readFitFile, findWatchPauses, lapToIndices,
                          findMovingStart, askDataCheck,
                          loadProcessingDecisions, saveProcessingDecision)

#______________________________________________________________________________
# Define constants and options

# A gap in the timestamps longer than this is the watch being paused between
# laps [sec]
minPauseSec = 100

# The top of the trail. Longitude in semicircles, as the watch records it;
# points west of this are off the part of the trail being segmented. Found by
# guess and check against this trail, so it does not transfer to another one
topOfTrailLong = -1255001500.0

# The downhill is only allowed to end after the runner has covered this much
# of the lap, so that a pause early on is not mistaken for the finish [m]
minDistanceS3 = 1600

oPath = 'Z:/Testing Segments/Outdoor/TrailRunning/2023/EH_Trail_HeelLockTrail_Perf_May23/'
fPath = oPath + 'Watch/'
fileExt = r".fit"
entries = [fName for fName in os.listdir(fPath) if fName.endswith(fileExt)]

# The qual sheet carries the configuration each lap was run in
configs_df = pd.read_excel(oPath + 'Qual_EH_Trail_HeelLockTrail_Perf_May23.xlsx')

save_on = 0             # 0 = no save, 1 = write the outcomes file

# 0 = no data check, nothing is asked or recorded
# 1 = ask only about files with no recorded decision (the normal setting)
# 2 = re-review EVERY file, including ones previously rejected. Use after
#     changing processing, when earlier decisions may no longer hold
data_check = 1

# The decisions recorded by previous runs of this script, so a file already
# judged is not put up for review a second time
scriptName = 'trailrun_GPSdata_segmenttrail_continuous'
decisions = loadProcessingDecisions(fPath, scriptName)

#______________________________________________________________________________
# Preallocate variables
Subject = []
Config = []
Sesh = []

s1_time = []
s1_avgspeed = []
s1_avghr = []
s1_avgpwr = []
s1_end = []

s2_time = []
s2_avgspeed = []
s2_avghr = []
s2_avgpwr = []
s2_start = []
s2_end = []

s3_time = []
s3_avgspeed = []
s3_avghr = []
s3_avgpwr = []
s3_start = []

sO_time = []

#______________________________________________________________________________
# Index through the files
for ii in range(0,len(entries)):
    fName = entries[ii]
    print(fName)

    sub = fName.split(sep = "_")[0]

    # One decision per FILE: a file is one subject's whole session, and its
    # laps are segmented by the same boundaries, so they are judged together
    trialStem = fName.replace(fileExt, '')

    priorDecision = decisions.get(trialStem, '')
    if priorDecision == 'bad' and data_check != 2:
        print('   Previously excluded, skipping: ' + trialStem)
        continue

    # A watch paired with no heart rate strap or power meter writes neither
    if fName.count('GPSonly'):
        metrics = 0
    else:
        metrics = 1

    df = readFitFile(fPath + fName)

    # Extract config information for the subject, taken in the order the laps
    # were run rather than the order the rows happen to sit in the sheet. The
    # two agree for all ten subjects here, but only one of them is the reason
    subconfig = configs_df[configs_df.Subject == sub]
    subconfig = subconfig.sort_values('Order')
    subconfig = subconfig.reset_index(drop = True)

    #__________________________________________________________________________
    # Segment the data into the number of expected loops

    # Expecting 3 loops: find the points where the watch was paused and
    # restarted
    splits = findWatchPauses(df.timestamp, minPauseSec)
    nLaps = len(splits) + 1
    print('   ' + str(nLaps) + ' laps detected')

    if len(subconfig.Config) != nLaps:
        print('   ' + str(nLaps) + ' laps found but the qual sheet lists ' +
              str(len(subconfig.Config)) + ' configs, file skipped')
        continue

    #__________________________________________________________________________
    # Find the segment boundaries of every lap, so the check below can show
    # the whole file at once and be answered once
    lapResults = []

    for jj in range(nLaps):
        subdf = lapToIndices(df, splits, jj)
        subdf.distance = subdf.distance - subdf.distance[0]

        #______________________________________________________________________
        # Indicate the top of the trail to find the different portions of the
        # run
        idx = subdf.position_long < topOfTrailLong

        seg_long = np.array(subdf.position_long)+0.0 # adding 0.0 is just to make sure that the array is float
        seg_long[idx] = np.nan
        seg_lat = np.array(subdf.position_lat)+0.0 # adding 0.0 is just to make sure that the array is float
        seg_lat[idx] = np.nan

        # Where the runner starts moving, in THIS LAP's frame. Previously
        # taken from the whole file, which is a different frame for every lap
        # after the first: it moved 20 of these 30 laps, by up to 27 s on a
        # segment of about 215 s
        idx_start_trial = findMovingStart(subdf.cadence)

        # Segment 1 ends at the southernmost point, segment 2 at the
        # northernmost
        idx_end_s1 = np.nanargmin(seg_lat)
        idx_end_s2 = np.nanargmax(seg_lat)

        # Segment 3 ends where the runner stops, but only once they are far
        # enough round the lap for a stop to mean the finish
        [idx_dist] = np.where(subdf.distance > minDistanceS3)
        [idx_cadence] = np.where(subdf.cadence[idx_dist] == 0)

        if len(idx_cadence) > 0:
            idx_end_s3 = idx_dist[idx_cadence[0]] - 1
        else:
            [moving] = np.where(subdf.cadence > 0)
            idx_end_s3 = moving[-1]

        lapResults.append([jj, subdf, seg_lat, idx_start_trial, idx_end_s1,
                           idx_end_s2, idx_end_s3])

    #__________________________________________________________________________
    # Visual data quality check
    #
    # Asked once for the whole file, showing every lap, and placed before the
    # metrics are computed so a file rejected here does not first pay for
    # itself
    answer = True # Defaulting to true: in case data_check is 0

    if priorDecision == 'good' and data_check == 1:
        print('   Previously accepted, not asking again: ' + trialStem)
    elif data_check >= 1:
        plt.figure(104, figsize = (14, 4))
        plt.clf()

        for jj in range(len(lapResults)):
            [lapNo, subdf, seg_lat, idx_start_trial, idx_end_s1, idx_end_s2,
             idx_end_s3] = lapResults[jj]

            plt.subplot(1, len(lapResults), jj+1)

            # Both traces, because the gaps in seg_lat are the longitude mask
            # rather than missing data, and a reviewer should be able to tell
            # those two apart at a glance
            plt.plot(subdf.position_lat, color = '0.85',
                     label = 'all of the lap')
            plt.plot(seg_lat, color = '0.4', label = 'used for boundaries')
            plt.axvline(idx_start_trial, color = 'g', label = 'start')
            plt.axvline(idx_end_s1, color = 'b', label = 'end S1 (uphill)')
            plt.axvline(idx_end_s2, color = 'm', label = 'end S2 (flat)')
            plt.axvline(idx_end_s3, color = 'r', label = 'end S3 (downhill)')
            plt.xlabel('Sample')

            if jj == 0:
                plt.ylabel('Latitude')
                plt.legend(fontsize = 6)

            plt.title('Lap ' + str(lapNo+1) + ': ' +
                      str(subconfig.Config[lapNo]))

        plt.suptitle(trialStem)
        plt.tight_layout()

        # Drawn before the dialog opens, so the window is not blank behind
        # the question
        plt.show(block = False)
        plt.pause(0.1)

        answer = askDataCheck()

        # Record the decision straight away, inside the loop, so a file that
        # fails later keeps every decision made so far
        if answer is not None and (priorDecision == '' or data_check == 2):
            if answer == False:
                saveProcessingDecision(fPath, scriptName, trialStem, 'bad',
                                       Subject=sub,
                                       reason='rejected at the segmentation check')
            else:
                saveProcessingDecision(fPath, scriptName, trialStem, 'good',
                                       Subject=sub)

    # askDataCheck returns None when the dialog was closed rather than
    # answered. Nothing is recorded then, and the file is left for the next
    # pass rather than being written off on a kernel restart
    if answer == False:
        print('   Rejected at the data check: ' + trialStem)
        continue
    if answer is None:
        print('   Check was interrupted, nothing recorded: ' + trialStem)
        continue

    #__________________________________________________________________________
    # Compute the metrics for every lap of this file
    for jj in range(len(lapResults)):
        [lapNo, subdf, seg_lat, idx_start_trial, idx_end_s1, idx_end_s2,
         idx_end_s3] = lapResults[jj]

        lapStart = subdf.timestamp[idx_start_trial]

        #______________________________________________________________________
        # Segment 1: Uphill
        s1_dur = (subdf.timestamp[idx_end_s1] - lapStart).total_seconds()
        s1_time.append(s1_dur)
        s1_end.append(s1_dur - 2)
        s1_avgspeed.append(np.nanmean(subdf.speed[idx_start_trial:idx_end_s1]))

        if metrics == 1:
            s1_avghr.append(np.nanmean(subdf.heart_rate[idx_start_trial:idx_end_s1]))
            s1_avgpwr.append(np.nanmean(subdf.power[idx_start_trial:idx_end_s1]))
        else:
            s1_avghr.append(np.nan)
            s1_avgpwr.append(np.nan)

        #______________________________________________________________________
        # Segment 2: Flat-ish
        s2_dur = (subdf.timestamp[idx_end_s2] - subdf.timestamp[idx_end_s1]).total_seconds()
        s2_fromStart = (subdf.timestamp[idx_end_s1] - lapStart).total_seconds()
        s2_toEnd = (subdf.timestamp[idx_end_s2] - lapStart).total_seconds()
        s2_time.append(s2_dur)
        s2_start.append(s2_fromStart + 2)
        s2_end.append(s2_toEnd - 2)
        s2_avgspeed.append(np.nanmean(subdf.speed[idx_end_s1:idx_end_s2]))

        if metrics == 1:
            s2_avghr.append(np.nanmean(subdf.heart_rate[idx_end_s1:idx_end_s2]))
            s2_avgpwr.append(np.nanmean(subdf.power[idx_end_s1:idx_end_s2]))
        else:
            s2_avghr.append(np.nan)
            s2_avgpwr.append(np.nan)

        #______________________________________________________________________
        # Segment 3: Downhill
        s3_dur = (subdf.timestamp[idx_end_s3] - subdf.timestamp[idx_end_s2]).total_seconds()
        s3_fromStart = (subdf.timestamp[idx_end_s2] - lapStart).total_seconds()
        s3_time.append(s3_dur)
        s3_start.append(s3_fromStart + 2)
        s3_avgspeed.append(np.nanmean(subdf.speed[idx_end_s2:idx_end_s3]))

        if metrics == 1:
            s3_avghr.append(np.nanmean(subdf.heart_rate[idx_end_s2:idx_end_s3]))
            s3_avgpwr.append(np.nanmean(subdf.power[idx_end_s2:idx_end_s3]))
        else:
            s3_avghr.append(np.nan)
            s3_avgpwr.append(np.nan)

        #______________________________________________________________________
        # Overall
        sO_time.append((subdf.timestamp[idx_end_s3] - lapStart).total_seconds())

        #______________________________________________________________________
        # Append Subject + Configuration + Sesh
        Subject.append(sub)
        Config.append(subconfig.Config[lapNo])
        Sesh.append(lapNo+1)

#______________________________________________________________________________
# Save
#
# Order and Sesh hold the same number. The lap number IS the order the laps
# were run in, and Order is the name every other PFL export uses, but Sesh is
# what the existing analyses of this collection read, so both are written
outcomes = pd.DataFrame({'Subject':list(Subject), 'Config': list(Config), 'Order': list(Sesh), 'Sesh': list(Sesh), 'TimeOverall': list(sO_time),
                          'TimeS1': list(s1_time), 'EndS1': list(s1_end), 'AvgSpeedS1':list(s1_avgspeed),'AvgHRS1':list(s1_avghr),
                          'AvgPowerS1':list(s1_avgpwr),'TimeS2': list(s2_time), 'StartS2': list(s2_start), 'EndS2': list(s2_end), 'AvgSpeedS2':list(s2_avgspeed),'AvgHRS2':list(s2_avghr),
                          'AvgPowerS2':list(s2_avgpwr),'TimeS3': list(s3_time), 'StartS3': list(s3_start), 'AvgSpeedS3':list(s3_avgspeed),'AvgHRS3':list(s3_avghr),
                          'AvgPowerS3':list(s3_avgpwr)})

if save_on == 1 and data_check < 2:
    # Note: written fresh each run, never appended. index=False as well - the
    # previous version wrote the dataframe index as a nameless first column,
    # which is the leading comma in the CombinedGPS.csv already on the share
    outcomes.to_csv(fPath + 'CombinedGPS.csv', header=True, index = False)
