"""Live public-feed connectors. Each connector returns normalized events."""

from .base import ConnectorResult
from .adsbfi import fetch_adsbfi_flights
from .adsb_lol import fetch_adsb_lol_flights
from .airnow import fetch_airnow
from .baro import fetch_baro_pressure
from .celestrak import fetch_celestrak_passes
from .drap import fetch_noaa_drap
from .emsc import fetch_emsc
from .faa_tfr import fetch_faa_tfr
from .faa_nas import fetch_faa_nas
from .firms import fetch_firms
from .gdacs import fetch_gdacs_rss
from .gdelt import fetch_gdelt
from .goes import fetch_noaa_goes
from .google_news import fetch_google_news
from .eonet import fetch_nasa_eonet
from .ioda import fetch_ioda
from .lightning import fetch_open_meteo_lightning
from .nexrad import fetch_nexrad_level2
from .nga_msi import fetch_nga_msi
from .norfolk_cad import fetch_norfolk_fire_calls
from .nws import fetch_nws_alerts
from .nws_marine import fetch_nws_marine
from .ofac import fetch_ofac_sdn
from .ooni import fetch_ooni
from .noaa import fetch_noaa_coops, fetch_noaa_ndbc
from .open_meteo_air import fetch_open_meteo_air
from .opensky import fetch_opensky_flights
from .portwatch import fetch_portwatch
from .reliefweb import fetch_reliefweb
from .swpc import fetch_swpc_kp
from .swpc_dst import fetch_swpc_dst
from .usgs import fetch_usgs

__all__ = [
    "ConnectorResult", "fetch_firms", "fetch_usgs", "fetch_gdelt", "fetch_google_news", "fetch_ioda",
    "fetch_swpc_kp", "fetch_emsc", "fetch_baro_pressure", "fetch_swpc_dst",
    "fetch_nws_alerts", "fetch_nws_marine", "fetch_nexrad_level2", "fetch_opensky_flights",
    "fetch_adsbfi_flights", "fetch_adsb_lol_flights", "fetch_airnow", "fetch_faa_tfr",
    "fetch_nga_msi", "fetch_open_meteo_air", "fetch_open_meteo_lightning",
    "fetch_celestrak_passes", "fetch_gdacs_rss", "fetch_nasa_eonet", "fetch_ofac_sdn",
    "fetch_portwatch", "fetch_reliefweb", "fetch_noaa_ndbc", "fetch_noaa_coops",
    "fetch_faa_nas", "fetch_noaa_goes", "fetch_norfolk_fire_calls",
    "fetch_noaa_drap", "fetch_ooni",
]
