# Copyright 2026 - Foobucket

"""Declare UDOT's documented endpoints and local refresh intervals."""

from dataclasses import dataclass

DOMAIN = "udot_utah"
API_ORIGIN = "https://www.udottraffic.utah.gov"


@dataclass(frozen=True, slots=True)
class FeedDefinition:
    """One UDOT metadata resource and its independent freshness interval."""

    name: str
    path: str
    interval: int


# https://www.udottraffic.utah.gov/developers/doc
# UDOT publishes the endpoint contracts and one request quota. These intervals
# are application cache lifetimes in seconds.
FEEDS: dict[str, FeedDefinition] = {
    "events": FeedDefinition("Traffic events", "/api/v2/get/event", 120),
    "alerts": FeedDefinition("Public alerts", "/api/v2/get/alerts", 120),
    "roadconditions": FeedDefinition("Current road conditions", "/api/v3/get/roadconditions", 300),
    "weatherstations": FeedDefinition("Road weather stations", "/api/v2/get/weatherstations", 300),
    "cameras": FeedDefinition("Traffic cameras", "/api/v2/get/cameras", 900),
    "messagesigns": FeedDefinition("Overhead message signs", "/api/v2/get/messagesigns", 180),
    "snowplows": FeedDefinition("Snowplow locations", "/api/v2/get/servicevehicles", 180),
    "forecast": FeedDefinition("Forecast road conditions", "/api/v2/get/futuredrivingconditions", 600),
    "mountainpasses": FeedDefinition("Mountain passes", "/api/v2/get/mountainpasses", 600),
    "restareas": FeedDefinition("Rest areas", "/api/v2/get/restareas", 86_400),
}
