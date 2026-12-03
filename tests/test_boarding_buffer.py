import unittest

import numpy as np

from scripts.general.buildDataset import minplus_block


class BoardingBufferTest(unittest.TestCase):
    def evaluate(self, car_to_station, train, station_to_cell, direct):
        output = np.zeros((1, 1), dtype=np.uint16)
        modes = np.zeros((1, 1), dtype=np.uint8)
        minplus_block(
            np.array([[car_to_station]], dtype=np.float32),
            np.array([[train]], dtype=np.float32),
            np.array([[station_to_cell]], dtype=np.float32),
            np.array([[direct]], dtype=np.float32),
            output,
            modes,
        )
        return int(output[0, 0]), int(modes[0, 0])

    def test_boarding_only_applies_to_positive_train_time(self):
        cases = (
            (10, 20, 15, np.inf, (50, 1)),
            (10, 0, 15, np.inf, (25, 0)),
            (10, 20, 15, 45, (45, 0)),
        )
        for car, train, station, direct, expected in cases:
            with self.subTest(car=car, train=train, station=station, direct=direct):
                self.assertEqual(self.evaluate(car, train, station, direct), expected)


if __name__ == '__main__':
    unittest.main()
