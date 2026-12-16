
def SiPM_percentage_of_total(filepath, siphra, adc_min=False, adc_max=False):

    import pandas as pd
    import numpy as np
    import matplotlib
    matplotlib.use('TkAgg')
    import matplotlib.pyplot as plt
    import seaborn as sns

    # Read CSV
    file = pd.read_csv(filepath)

    channels = [f"Ch{i}" for i in range(1, 17)]

    data = file[channels]
    total_adc = file["Manual_sum"]

    # Filter events within ADC interval
    if adc_max and adc_min:
        filtered_data = data[
            (total_adc >= adc_min) &
            (total_adc <= adc_max)
        ].copy()

        filtered_total = total_adc[
            (total_adc >= adc_min) &
            (total_adc <= adc_max)
        ]
    else:
        filtered_data = data.copy()
        filtered_total = total_adc

    # Avoid division by zero
    filtered_total = filtered_total.replace(0, np.nan)

    # Calculate percentage contribution for every event
    # Each row becomes:
    # channel_value / summed_value * 100
    percentage_contribution = (
        filtered_data.div(filtered_total, axis=0)
    ) * 100

    # Average percentage contribution per channel
    avg_percentage = percentage_contribution.mean(axis=0)

    # Mapping channel -> pixel
    channel_to_pixel = {
        "Ch1": "A1",
        "Ch2": "B1",
        "Ch3": "C1",
        "Ch4": "D1",
        "Ch5": "A2",
        "Ch6": "B2",
        "Ch7": "C2",
        "Ch8": "D2",
        "Ch9": "A3",
        "Ch10": "B3",
        "Ch11": "C3",
        "Ch12": "D3",
        "Ch13": "A4",
        "Ch14": "B4",
        "Ch15": "C4",
        "Ch16": "D4",
    }

    # Empty 4x4 matrix
    heatmap_data = np.zeros((4, 4))

    col_map = {"A": 0, "B": 1, "C": 2, "D": 3}

    # Fill matrix
    for ch, perc in avg_percentage.items():

        pixel = channel_to_pixel[ch]

        col_letter = pixel[0]
        row_number = int(pixel[1])

        row_idx = row_number - 1
        col_idx = col_map[col_letter]

        heatmap_data[row_idx, col_idx] = perc

    # Pixel labels
    labels = np.array([
        ["Ch1", "Ch2", "Ch3", "Ch4"],
        ["Ch5", "Ch6", "Ch7", "Ch8"],
        ["Ch9", "Ch10", "Ch11", "Ch12"],
        ["Ch13", "Ch14", "Ch15", "Ch16"],
    ])



    # Plot
    plt.figure(figsize=(7, 6))

    ax = sns.heatmap(
        heatmap_data,
        annot=True,
        fmt=".2f",
        cmap="hot",
        vmin=2,
        vmax=10,
        cbar_kws={
            "label": "Average contribution to total signal (%)"
        }
    )

    # Add pixel labels
    for i in range(4):
        for j in range(4):
            ax.text(
                j + 0.5,
                i + 0.2,
                labels[i, j],
                ha="center",
                va="center",
                color="cyan",
                fontsize=9,
                fontweight="bold"
            )

    plt.title(
        f"Average percentage contribution per SiPM pixel in photopeak,\n"
        f"Detector {siphra}"
    )

    plt.tight_layout()
    plt.show()


if __name__ == '__main__':

    adc_min = 100*16
    adc_max = 200*16



    SiPM_percentage_of_total(
        '../data/261126/SUBT_A_10_LED_72ns.csv',
        'A'
    )

    SiPM_percentage_of_total(
        '../data/261126/SUBT_A_10_LED_72ns.csv',
        'B'
    )
