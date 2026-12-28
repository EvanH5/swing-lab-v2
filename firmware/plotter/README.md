# plotter

Streams raw MPU-6050 (GY-521) readings over serial at 115200 baud for the Arduino Serial Plotter.
Output per line: AccelX, AccelY, AccelZ (m/s²), GyroX, GyroY, GyroZ (rad/s), roughly every 10 ms.

Libraries: Adafruit MPU6050, Adafruit Unified Sensor.

Current settings: accel ±16 g, gyro ±250 °/s, onboard low-pass 21 Hz.
For full swings, use gyro ±2000 °/s and a wider bandwidth (e.g. 260 Hz), or readings will clip and the impact spike will be smoothed away.
