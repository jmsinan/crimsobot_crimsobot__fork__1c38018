from collections import namedtuple
from typing import List, Optional, Tuple

import aiohttp
import pendulum
import tabulate
from geopy.geocoders import Nominatim
from geopy.location import Location
from lxml import html
from timezonefinder import TimezoneFinder

from config import TOMTOM_API_KEY


ISSPass = namedtuple(
    'ISSPass',
    'date mag start_time start_alt start_az highest_time highest_alt highest_az end_time end_alt end_az'
)


# Convert heavens-above data from UTC to local time
def swap_tz(time_string: str, lat: float, lon: float) -> pendulum.DateTime:
    timezone = TimezoneFinder().timezone_at(lng=lon, lat=lat)
    # Ignored because .parse() is Union[Date, Time, DateTime, Duration] - and only DateTime has .in_timezone()
    time = pendulum.parse(time_string).in_timezone(timezone)  # type: ignore

    return time


def where_are_you(location: str) -> Optional[Location]:
    """ input: string (location search)
       output: Nominatim object"""

    geolocator = Nominatim(user_agent='crimsoBOT/astronomy')
    return geolocator.geocode(location)


async def get_iss_loc(query: str) -> Tuple[Optional[float], Optional[float], Optional[str], List[ISSPass]]:
    location = where_are_you(query)
    if not location:
        return None, None, None, []

    lat = round(location.latitude, 4)
    lon = round(location.longitude, 4)

    url = 'https://www.heavens-above.com/PassSummary.aspx?satid=25544&lat={}&lng={}'.format(lat, lon)

    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            text = await response.text()
            tree = html.fromstring(text.strip('Â'))

    prefix = '/html/body/form/table/tr[3]/td[1]/table[3]/tr'
    rows = []

    for table_row in range(1, 11):
        row_exists = tree.xpath(f'{prefix}[{table_row}]')
        if not row_exists:
            break

        # The first item in this list is the 'date' cell of the current table row. Since this specific column is
        # structured differently in the html, we can't get its value the same way we do for all of the other cells.
        data = [tree.xpath(f'{prefix}[{table_row}]/td[1]/a')[0].text]
        for item in range(2, 12):  # We start at 2 since we already have cell 1 of this row
            result = tree.xpath(f'{prefix}[{table_row}]/td[{item}]')[0].text
            if item in (3, 6, 9):  # These are time strings - we need to swap them to local time
                result = swap_tz(result, lat, lon).format('h:mm A')

            data.append(result)

        # Pack all of the data into a namedtuple
        rows.append(ISSPass(*data))

    return lat, lon, url, rows


def format_passes(passes: List[ISSPass]) -> str:
    headers = [
        '\nDate',
        '\nMag.',
        'Start\nTime',
        '\nAlt.',
        '\nAz.',
        'Highest \nTime',
        '\nAlt.',
        '\nAz.',
        'End\nTime',
        '\nAlt.',
        '\nAz.',
    ]

    return tabulate.tabulate(passes, headers=headers)


def whereis(query: str) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    # Nomanatim geocoder
    location = where_are_you(query)

    # return None if no location found
    if not location:
        return None, None, None

    lat = round(location.latitude, 6)
    lon = round(location.longitude, 6)

    # get bounding box from raw dict to calculate appropriate zoom level
    bounding = location.raw['boundingbox']

    # calculate the size of the bounding box to determine zoom level
    # smaller bounding box = higher zoom (more zoomed in)
    # larger bounding box = lower zoom (more zoomed out)
    dlat = abs(lat - float(bounding[0]))
    dlon = abs(lon - float(bounding[2]))

    # use the larger of the two deltas to ensure the entire area fits
    delta = max(dlat, dlon)

    # map delta to zoom level (1-10 range)
    # empirically determined: smaller delta needs higher zoom
    if delta < 0.01:
        zoom = 10
    elif delta < 0.05:
        zoom = 9
    elif delta < 0.1:
        zoom = 8
    elif delta < 0.5:
        zoom = 7
    elif delta < 1:
        zoom = 6
    elif delta < 2:
        zoom = 5
    elif delta < 5:
        zoom = 4
    elif delta < 10:
        zoom = 3
    elif delta < 20:
        zoom = 2
    else:
        zoom = 1

    # TomTom API URL
    url_template = (
        'https://api.tomtom.com/map/1/staticimage?'
        'layer=basic&style=night&format=png&'
        'key={}&zoom={}&center={},{}&width=1036&height=1036&language=NGT'
    )
    url = url_template.format(TOMTOM_API_KEY, zoom, lon, lat)

    return lat, lon, url
