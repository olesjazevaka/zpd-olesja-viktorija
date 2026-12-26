from machine import Pin, I2S
import time
import math
import struct

# INMP441 pins un transistor output
I2S_SCK = 4
I2S_WS = 5
I2S_SD = 6
transistor = Pin(7, Pin.OUT)
transistor.value(0)

# Settings 1
SAMPLE_RATE = 16000
BUFFER_SIZE = 1024
I2S_BUFFER_SIZE = 8192

# Settings 2: 
#Sound theshold - mainīgais,ar ko tālāk ciklā salīdzinā skaņas "skaļumu" (RMS)
#Min tone ratio - mainīgais, ar ko tālāk ciklā salīdzinā, vai ir atšķirība starp visstiprako frekvenci un to, kas ir otrā
SOUND_THRESHOLD = 120000000
TRIGGER_TIME = 1500


FREQUENCIES = (50,100,200,
    700, 750, 800, 1050, 1075, 1170
)
#first pattern settings
LOW_FREQUENCIES = (700, 750, 800)
HIGH_FREQUENCIES = (1075, 1050, 1170)
MIN_TONE_RATIO = 5
MIN_WAIT_TIME = 900
MAX_WAIT_TIME = 4000
# second pattern settings
FINAL_FREQ = (50,100,200,1113)
FINAL_SKAITS = 2
FINAL_MIN_TIME = 1500
FINAL_MAX_TIME = 5000
FINAL_TONE_RATIO = 15
final_sequence_count = 0
final_first_tone_time = 0
# third pattern settings
EXTRA_FREQ = (2400,1350,50,100,200)
EXTRA_TIME_MIN = 100
EXTRA_TIME_MAX = 1700
EXTRA_MIN_TONE_RATIO = 20
extra_sequence_state = 0
extra_first_tone = 0
extra_first_tone_time = 0


# Goertzel koeficienti (jau izrēķināti, lai tālāk tos būtu vieglāk izmantot rakstot Goertzel analysis)
# coefficiens for 1st pattern
COEFFICIENTS = []
for frequency in FREQUENCIES:
    omega = 2 * math.pi * frequency / SAMPLE_RATE
    COEFFICIENTS.append(2 * math.cos(omega))
# coefficiens for 2st pattern
FINAL_COEFFICIENTS = []

for frequency in FINAL_FREQ:
    omega = 2 * math.pi * frequency / SAMPLE_RATE
    FINAL_COEFFICIENTS.append(2 * math.cos(omega))
# coefficiens for 3st pattern
EXTRA_COEFFICIENTS = []
for frequency in EXTRA_FREQ:
    omega = 2 * math.pi * frequency / SAMPLE_RATE
    EXTRA_COEFFICIENTS.append(2 * math.cos(omega))
# Inicializēt mikrofonu, lai saņemtu audio datus un veiktu skaņas analīzi
mic = I2S(
    0,
    sck=Pin(I2S_SCK),
    ws=Pin(I2S_WS),
    sd=Pin(I2S_SD),
    mode=I2S.RX,
    bits=32,
    format=I2S.MONO,
    rate=SAMPLE_RATE,
    ibuf=I2S_BUFFER_SIZE
)

buffer = bytearray(BUFFER_SIZE * 4)

# Output state
output_active = False
output_start = 0

# Siren detection state

first_tone_time = 0
second_tone_time = 0
sequence_state = 0
first_tone_type = 0

event_armed = True

print("INMP441 initialized")
print("Siren detection started")
print("Waiting for a possible siren...")

device_start_time = time.ticks_ms()

#Šīs koda cikls pārliecinās, vai ir pietiekami daudz datu un vai tos var ņemt grupiņās pa 4

while True:
    count = mic.readinto(buffer)

    if not count:
        continue

    count -= count % 4
    samples = count // 4

    if samples < 512:
        continue

# Calculate RMS un nolasīt mikrofona samples
    total = 0
    sample_values = []

    for i in range(0, count, 4):
        sample = struct.unpack_from("<i", buffer, i)[0]
        sample_values.append(sample)
        total += sample * sample

    rms = math.sqrt(total / samples)
    now = time.ticks_ms()
    elapsed_time = time.ticks_diff(now, device_start_time)

# Pārbaudīt outputu, lai tas būtu aktīvs tikai noteikto laiku
    if output_active:
        if time.ticks_diff(now, output_start) >= TRIGGER_TIME:
            transistor.value(0)
            output_active = False
            sequence_state = 0
            event_armed = True
            print("Transistor output OFF")
            print("Waiting for the next siren")

        continue

# Neņemt vērā klusu signālu
    if rms < SOUND_THRESHOLD:
        event_armed = True
        continue

    # Nobīdīt signālu tā, lai vidējā vērtība būtu 0
    mean = sum(sample_values) // samples
    centered = [x - mean for x in sample_values]

# Goertzel analysis for 1st pattern
    powers = []

    for coefficient in COEFFICIENTS:
        s1 = 0.0
        s2 = 0.0

        for sample in centered:
            s0 = sample + coefficient * s1 - s2
            s2 = s1
            s1 = s0

        power = s1 * s1 + s2 * s2 - coefficient * s1 * s2
        powers.append(max(0, power))
# Goertzel analysis for 3rd pattern 
    extra_powers = []
    for coefficient in EXTRA_COEFFICIENTS:
        s1 = 0.0
        s2 = 0.0

        for sample in centered:
            s0 = sample + coefficient * s1 - s2
            s2 = s1
            s1 = s0
            
        power = s1 * s1 + s2 * s2 - coefficient * s1 * s2
        extra_powers.append(max(0, power))
        
    # Goertzel analysis for 2nd pattern    
    final_powers = []

    for coefficient in FINAL_COEFFICIENTS:
        s1 = 0.0
        s2 = 0.0

        for sample in centered:
            s0 = sample + coefficient * s1 - s2
            s2 = s1
            s1 = s0

        power = s1 * s1 + s2 * s2 - coefficient * s1 * s2
        final_powers.append(max(0, power))

# Atrast frekvenču joslu ar vislielāko signāla jaudu
# Find strongest frequency for 1st pattern
    strongest_band = 0
    strongest_power = powers[0]
    second_power = 0

    for i in range(1, len(powers)):
        if powers[i] > strongest_power:
            second_power = strongest_power
            strongest_power = powers[i]
            strongest_band = i
        elif powers[i] > second_power:
            second_power = powers[i]
    detected_freq = FREQUENCIES[strongest_band]
# Reaģē tikai uz frekvencem, kuru jauda ir daudz lielākā nekā otrai spēcīgākajai frekvencei

    if second_power <= 0:
        tone_ratio = 100.0
    else:
        tone_ratio = strongest_power / second_power
 
# Find strongest frequency for 2nd pattern
    final_strongest_band = 0
    final_strongest_power = final_powers[0]
    final_second_power = 0

    for i in range(1, len(final_powers)):
        if final_powers[i] > final_strongest_power:
            final_second_power = final_strongest_power
            final_strongest_power = final_powers[i]
            final_strongest_band = i
        elif final_powers[i] > final_second_power:
            final_second_power = final_powers[i]


    if final_second_power <= 0:
        final_tone_ratio = 100.0
    else:
        final_tone_ratio = (
            final_strongest_power / final_second_power
    )

    detected_final_freq = FINAL_FREQ[final_strongest_band]
    print(
    "FINAL CHECK | Freq:", detected_final_freq,
    "| Ratio:", final_tone_ratio,
    "| Count:", final_sequence_count
)

# Find strongest frequency for 3rd pattern

    extra_strongest_band = 0
    extra_strongest_power = extra_powers[0]
    extra_second_power = 0

    for i in range(1, len(extra_powers)):

        if extra_powers[i] > extra_strongest_power:

            extra_second_power = extra_strongest_power
            extra_strongest_power = extra_powers[i]
            extra_strongest_band = i

        elif extra_powers[i] > extra_second_power:

            extra_second_power = extra_powers[i]


    if extra_second_power <= 0:
        tone_ratio_extra = 100.0
    else:
        tone_ratio_extra = extra_strongest_power / extra_second_power


    detected_extra_freq = EXTRA_FREQ[extra_strongest_band]

  #...................................................................................  

    #print(
        #"Time: {:.2f}s | RMS: {:.0f} | Freq: {} Hz | "
        #"Ratio: {:.2f} | State: {} | Armed: {}".format(
           # elapsed_time / 1000,
           # rms,
            #detected_freq,
            #tone_ratio,
            
            #sequence_state,
            #event_armed
       # )
   # )
#..................................................................................................
#pattern analysis
#.................................................................................................. 
    is_low = detected_freq in LOW_FREQUENCIES
    is_high = detected_freq in HIGH_FREQUENCIES
    valid_tone = (
        tone_ratio > MIN_TONE_RATIO
        and (is_low or is_high)
)
# if no signal for 1st pattern check 3rd pattern signal
    if not valid_tone:

        event_armed = True #for 3rd pattern

        extra_valid_tone = (
        tone_ratio_extra > EXTRA_MIN_TONE_RATIO
        and detected_extra_freq in (1350, 2400)
    )

    # if no 1st and 3rd pattern signal check 2nd pattern signal (simple and extra)
        if not extra_valid_tone:

            final_valid_tone = (
                detected_final_freq == 1113
                and final_tone_ratio > FINAL_TONE_RATIO
        )
        
    # if there is valid 2nd pattern signal (final)
#........................................................................................................
            if final_valid_tone:

                if final_sequence_count == 0:

                    final_first_tone_time = now

                final_sequence_count += 1

                final_elapsed = time.ticks_diff(
                    now,
                    final_first_tone_time
                )

                print(
                    "FINAL: Signal detected | Count:",
                    final_sequence_count,
                    "| Time:",
                    final_elapsed
                )

                if final_elapsed > FINAL_MAX_TIME:

                    final_sequence_count = 1
                    final_first_tone_time = now

                    print("FINAL: Timeout, too long to wait")

                elif (
                    final_sequence_count >= FINAL_SKAITS
                    and final_elapsed >= FINAL_MIN_TIME
                ):

                    print("FINAL: SIREN DETECTED!")

                    transistor.value(1)

                    output_active = True
                    output_start = now

                    sequence_state = 0
                    extra_sequence_state = 0
                    final_sequence_count = 0

                    print("FINAL: Transistor output ON")

                    continue

            continue
        
    # if there was no 1st pattern's signal and was 3rd pattern's signals analyze these (extra)
#............................................................................................................
        extra_now = now

        if extra_sequence_state == 0:

            extra_first_tone = detected_extra_freq
            extra_first_tone_time = extra_now

            extra_sequence_state = 1

            print("EXTRA: First tone detected:", extra_first_tone)

    # Wait for 2nd frequency

        elif extra_sequence_state == 1:

            extra_wait = time.ticks_diff(
            extra_now,
            extra_first_tone_time
        )

            if extra_wait > EXTRA_TIME_MAX:

                print("EXTRA: Timeout")


                extra_first_tone = detected_extra_freq
                extra_first_tone_time = extra_now

                extra_sequence_state = 1

            elif extra_wait >= EXTRA_TIME_MIN:

                if detected_extra_freq != extra_first_tone: #checks that freqs are not re[eating

                    print("EXTRA: Second tone detected:", detected_extra_freq)

                    extra_sequence_state = 2
                    extra_first_tone = detected_extra_freq
                    extra_first_tone_time = extra_now

    #Wait for third frequency

        elif extra_sequence_state == 2:

            extra_wait = time.ticks_diff(
            extra_now,
            extra_first_tone_time
        )

            if extra_wait > EXTRA_TIME_MAX:

                print("EXTRA: Third tone timeout")

                extra_first_tone = detected_extra_freq
                extra_first_tone_time = extra_now

                extra_sequence_state = 1

            elif extra_wait >= EXTRA_TIME_MIN:

                if detected_extra_freq != extra_first_tone:

                    print("EXTRA: Third tone detected:", detected_extra_freq)
                    print("EXTRA: SIREN DETECTED!")

                    transistor.value(1)

                    output_active = True
                    output_start = now

                    sequence_state = 0
                    extra_sequence_state = 0

                    print("Transistor output ON")
                    
# if there was 1st pattern signal analyze it
#.....................................................................................
    
    if sequence_state == 0:

        if is_low or is_high:

            sequence_state = 1
            first_tone_time = now

            if is_low:
                first_tone_type = 1
                print("First LOW tone detected")

            else:
                first_tone_type = 2
                print("First HIGH tone detected")

            print("Waiting for the second tone")




    elif sequence_state == 1:

        wait_time = time.ticks_diff(now, first_tone_time)

        if wait_time > MAX_WAIT_TIME:

            print("Second tone too long to wait")

            sequence_state = 0

            
            if is_low or is_high:

                sequence_state = 1
                first_tone_time = now

                if is_low:
                    first_tone_type = 1
                else:
                    first_tone_type = 2

                print("new first tone detected")

        elif wait_time >= MIN_WAIT_TIME:



            if first_tone_type == 1 and is_high:

                print("low to high")
                print("siren detected")

                transistor.value(1)
                output_active = True
                output_start = now

                sequence_state = 0

                print("transistor output ON")




            elif first_tone_type == 2 and is_low:

                print("high to low")
                print("siren detected!")

                transistor.value(1)
                output_active = True
                output_start = now

                sequence_state = 0

                print("transistor output ON")
