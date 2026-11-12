# *****************************************************************************
#   Description: Functions useful while background subtracting histograms
#   Written by: Johanna Bark (KTH)
#
#   Date: 11/2026



def live_time(real_time, n_events, dead_time):
    """Function to calclulate detector live time"""
    T_l = real_time - n_events*dead_time
    return T_l

