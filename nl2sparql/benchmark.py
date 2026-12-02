"""The text-to-SPARQL benchmark: questions a logistics analyst would type, with gold queries.

Difficulty is the structure the answer needs, not the wording:

* ``lookup``: one or two hops from a named entity;
* ``join``: three or more hops, or a filter over typed literals;
* ``reasoning``: the time-window join that decides which readings belong to a shipment, aggregates
  over it, or negation -- the logic the competency questions exist to test.

The eight competency-question paraphrases reuse the gold logic of ``queries.rq``. Questions are
phrased without the vocabulary's own words where a person would not use them ("fridge" rather than
"RefrigeratedContainer", "too warm" rather than "maxTemperature").
"""

PREFIXES = """PREFIX cc:   <http://example.org/coldchain/vocab#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX xsd:  <http://www.w3.org/2001/XMLSchema#>
PREFIX sosa: <http://www.w3.org/ns/sosa/>
"""

_WINDOW = """  ?s cc:code ?shipment ; cc:transportedIn ?c .
  ?d a cc:DispatchEvent ; cc:eventOf ?s ; cc:eventTime ?t0 .
  ?a a cc:ArrivalEvent ; cc:eventOf ?s ; cc:eventTime ?t1 .
  ?o cc:observedContainer ?c ; cc:resultTime ?t ; cc:celsiusValue ?v .
  FILTER (?t >= ?t0 && ?t <= ?t1)"""

BENCHMARK = [
    # ---------------------------------------------------------------- lookup
    ("l01", "lookup", "Which carrier transports shipment S101?",
     "SELECT ?carrier WHERE { ?s cc:code \"S101\" ; cc:carriedBy/rdfs:label ?carrier . }"),
    ("l02", "lookup", "What container is S102 travelling in?",
     "SELECT ?container WHERE { ?s cc:code \"S102\" ; cc:transportedIn/cc:code ?container . }"),
    ("l03", "lookup", "How many doses are in lot VB-2609-07?",
     "SELECT ?doses WHERE { ?l cc:lotNumber \"VB-2609-07\" ; cc:doseCount ?doses . }"),
    ("l04", "lookup", "When does the Vaccine-A lot expire?",
     "SELECT ?expiry WHERE { ?l cc:ofProduct/rdfs:label \"Vaccine-A\"@en ; cc:expiryDate ?expiry . }"),
    ("l05", "lookup", "Which city is the Mysuru-Central warehouse in?",
     "SELECT ?city WHERE { ?w rdfs:label \"Mysuru-Central\"@en ; cc:city ?city . }"),
    ("l06", "lookup", "Who operates the warehouses?",
     "SELECT DISTINCT ?operator WHERE { ?w a cc:Warehouse ; cc:operatedBy/rdfs:label ?operator . }"),
    ("l07", "lookup", "What is the serial number of sensor T92?",
     "SELECT ?serial WHERE { ?t cc:code \"T92\" ; cc:serialNumber ?serial . }"),
    ("l08", "lookup", "List every shipment code.",
     "SELECT ?code WHERE { ?s a cc:Shipment ; cc:code ?code . }"),
    # ---------------------------------------------------------------- join
    ("j01", "join", "Which product is shipment S102 carrying?",
     "SELECT ?product WHERE { ?s cc:code \"S102\" ; cc:containsLot/cc:ofProduct/rdfs:label ?product . }"),
    ("j02", "join", "Which sensor is fitted in the fridge that carries S101?",
     "SELECT ?sensor WHERE { ?s cc:code \"S101\" ; cc:transportedIn/cc:fittedWith/cc:code ?sensor . }"),
    ("j03", "join", "Where does each shipment start and end?",
     "SELECT ?shipment ?origin ?destination WHERE { ?s cc:code ?shipment ; "
     "cc:origin/rdfs:label ?origin ; cc:destination/rdfs:label ?destination . }"),
    ("j04", "join", "What is the coldest temperature Vaccine-B may be stored at?",
     "SELECT ?min WHERE { ?p rdfs:label \"Vaccine-B\"@en ; cc:requiredRange/cc:minTemperature ?min . }"),
    ("j05", "join", "Which readings from sensor T91 were above 8 degrees, and when?",
     "SELECT ?time ?value WHERE { ?o cc:madeBySensor/cc:code \"T91\" ; cc:resultTime ?time ; "
     "cc:celsiusValue ?value . FILTER (?value > 8) }"),
    ("j06", "join", "When was S102 dispatched, and from which warehouse?",
     "SELECT ?time ?warehouse WHERE { ?d a cc:DispatchEvent ; cc:eventOf/cc:code \"S102\" ; "
     "cc:eventTime ?time ; cc:atFacility/rdfs:label ?warehouse . }"),
    ("j07", "join", "Which lots will expire before the end of 2027-06?",
     "SELECT ?lot ?expiry WHERE { ?l cc:lotNumber ?lot ; cc:expiryDate ?expiry . "
     "FILTER (?expiry < \"2027-07-01\"^^xsd:date) }"),
    ("j08", "join", "Which warehouse is responsible for the shipment of frozen vaccine?",
     "SELECT ?warehouse WHERE { ?s cc:containsLot/cc:ofProduct/cc:requiredRange/cc:maxTemperature ?max ; "
     "cc:responsibleWarehouse/rdfs:label ?warehouse . FILTER (?max < 0) }"),
    # ---------------------------------------------------------------- reasoning
    ("r01", "reasoning", "For each shipment, what does it carry, in which container, with which "
     "carrier, and which warehouse is responsible?",
     "SELECT ?shipment ?product ?container ?carrier ?responsible WHERE { ?s a cc:Shipment ; "
     "cc:code ?shipment ; cc:containsLot/cc:ofProduct/rdfs:label ?product ; "
     "cc:transportedIn/cc:code ?container ; cc:carriedBy/rdfs:label ?carrier ; "
     "cc:responsibleWarehouse/rdfs:label ?responsible . }"),
    ("r02", "reasoning", "What temperature range does each shipment have to be kept in?",
     "SELECT ?shipment ?min ?max WHERE { ?s cc:code ?shipment ; "
     "cc:containsLot/cc:ofProduct/cc:requiredRange ?r . ?r cc:minTemperature ?min ; "
     "cc:maxTemperature ?max . }"),
    ("r03", "reasoning", "Did any shipment get too warm or too cold while it was on the road? Give "
     "the shipment, time and temperature.",
     "SELECT ?shipment ?t ?v WHERE {\n" + _WINDOW + "\n  ?s cc:containsLot/cc:ofProduct/"
     "cc:requiredRange ?r . ?r cc:minTemperature ?min ; cc:maxTemperature ?max .\n"
     "  FILTER (?v < ?min || ?v > ?max) }"),
    ("r04", "reasoning", "How many temperature readings were taken during each shipment's journey?",
     "SELECT ?shipment (COUNT(?o) AS ?n) WHERE {\n" + _WINDOW + "\n} GROUP BY ?shipment"),
    ("r05", "reasoning", "What was the average in-transit temperature for each shipment?",
     "SELECT ?shipment (AVG(?v) AS ?mean) WHERE {\n" + _WINDOW + "\n} GROUP BY ?shipment"),
    ("r06", "reasoning", "How many readings has each sensor recorded in total?",
     "SELECT ?sensor (COUNT(?o) AS ?n) WHERE { ?o cc:madeBySensor/cc:code ?sensor . } "
     "GROUP BY ?sensor"),
    ("r07", "reasoning", "Which readings were taken before their shipment was dispatched?",
     "SELECT ?shipment ?t ?v WHERE { ?s cc:code ?shipment ; cc:transportedIn ?c . "
     "?d a cc:DispatchEvent ; cc:eventOf ?s ; cc:eventTime ?t0 . "
     "?o cc:observedContainer ?c ; cc:resultTime ?t ; cc:celsiusValue ?v . FILTER (?t < ?t0) }"),
    ("r08", "reasoning", "Which sensors have never recorded a temperature above freezing?",
     "SELECT ?sensor WHERE { ?t a cc:TemperatureSensor ; cc:code ?sensor . "
     "FILTER NOT EXISTS { ?o cc:madeBySensor ?t ; cc:celsiusValue ?v . FILTER (?v > 0) } }"),
]
