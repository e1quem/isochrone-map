#!/usr/bin/env python3
"""Single entry point for the car, transit, and isochrone pipeline."""
import argparse
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'


def parse_coord(value):
    try:
        lat_text, lon_text = value.split(',', 1)
        lat, lon = float(lat_text.strip()), float(lon_text.strip())
    except (ValueError, AttributeError):
        raise argparse.ArgumentTypeError('coordonnées attendues au format LAT,LON')
    if not math.isfinite(lat) or not -90 <= lat <= 90:
        raise argparse.ArgumentTypeError('latitude invalide')
    if not math.isfinite(lon) or not -180 <= lon <= 180:
        raise argparse.ArgumentTypeError('longitude invalide')
    return lat, lon


def run_script(script_name, arguments):
    script_path = SCRIPTS / script_name
    if not script_path.is_file():
        raise FileNotFoundError(f'Script introuvable: {script_path}')
    subprocess.run([sys.executable, '-B', str(script_path), *arguments],
                   cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(
        description='Lance les étapes gares, trains et carte isochrone dans l’ordre.')
    parser.add_argument('--nom', required=True, help='nom utilisé dans les fichiers de sortie')
    parser.add_argument('--coord', type=parse_coord, metavar='LAT,LON',
                        help='coordonnées de l’origine, latitude puis longitude')
    parser.add_argument('--lat', type=float, help='latitude (alternative à --coord)')
    parser.add_argument('--lon', type=float, help='longitude (alternative à --coord)')
    parser.add_argument('--budget', type=int, default=240,
                        help='budget en minutes (défaut : 240)')
    parser.add_argument('--pas', type=float, default=10,
                        help='pas de la grille en km (défaut : 10)')
    parser.add_argument('--workers', type=int, default=1,
                        help='nombre de blocs traités en parallèle (défaut : 1)')
    parser.add_argument('--mode', choices=('full', 'estimation'), default='full',
                        help='mode isochrone (défaut : full)')
    args = parser.parse_args()

    if args.coord is not None:
        if args.lat is not None or args.lon is not None:
            parser.error('utilisez --coord ou bien --lat avec --lon, pas les deux')
        lat, lon = args.coord
    else:
        if args.lat is None or args.lon is None:
            parser.error('indiquez --coord LAT,LON ou les deux options --lat et --lon')
        lat, lon = args.lat, args.lon
        if not math.isfinite(lat) or not -90 <= lat <= 90:
            parser.error('--lat invalide')
        if not math.isfinite(lon) or not -180 <= lon <= 180:
            parser.error('--lon invalide')

    if args.budget <= 0:
        parser.error('--budget doit être un entier strictement positif')
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être strictement positif')
    if args.workers < 1:
        parser.error('--workers doit être supérieur ou égal à 1')

    common = ['--nom', args.nom, '--lat', repr(lat), '--lon', repr(lon),
              '--budget', str(args.budget)]
    run_script('stations.py', common)
    run_script('trainSweep.py', common)
    run_script('isochrone.py', [
        *common, '--mode', args.mode, '--pas', str(args.pas),
        '--workers', str(args.workers),
    ])


if __name__ == '__main__':
    main()
