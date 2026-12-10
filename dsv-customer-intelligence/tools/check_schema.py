"""
Compare the SharePoint list schemas embedded in an .msapp (References/DataSources.json) with the
columns and column kinds the generated formulas expect.

    python3 tools/check_schema.py path/to/app.msapp

Export the .msapp from Power Apps Studio (File > Save as > This computer) after adding the six lists.
The file contains list metadata only (site URL, list and column names/types), no list items.
"""
import json
import sys
import zipfile

# display name -> expected kind: text | number | date | datetime | bool | choice | multichoice
EXPECTED = {
    "Master Deliveries": {
        "RouteNumber": "text", "StopKey": "text", "ShipmentID": "text", "ShipmentReference": "text",
        "DeliveryDate": "date", "Depot": "choice", "CourierCompany": "text", "StopNumber": "number",
        "LoopNumber": "number", "Sender": "text", "ReceiverName": "text", "ReceiverPostalCode": "text",
        "ReceiverPhone": "text", "TimeWindow": "text", "ETA": "text", "DeliveryType": "choice",
        "DeliveryStatus": "choice", "Begrund": "text", "SurveyStatus": "choice", "SurveyRating": "number",
        "SurveyComment": "text", "SurveyResponseDate": "datetime",
        "DeliveryConfirmedBy": "choice", "DeliveryConfirmedAt": "datetime",
    },
    "Survey Responses": {
        "Title": "text", "ShipmentID": "text", "SenderPhone": "text", "SurveyRating": "number",
        "SurveyComment": "text", "ReceivedDate": "datetime", "ProcessingStatus": "choice",
        "MasterDeliveryID": "number", "ProcessingNotes": "text", "ReviewedRating": "number",
        "ReviewedDate": "datetime", "ReviewedMasterID": "number",
    },
    "Delivery Statistics": {
        "StatisticsDate": "date", "Depot": "choice", "CourierCompany": "text", "RouteNumber": "text",
        "DeliveryType": "choice", "TotalStops": "number", "CompletedStops": "number", "PendingStops": "number",
        "FailedDeliveries": "number", "FailedPickups": "number", "UnknownStatusStops": "number",
        "SurveyResponses": "number", "RatedResponses": "number", "RatingSum": "number", "Rating1": "number",
        "Rating2": "number", "Rating3": "number", "Rating4": "number", "Rating5": "number",
        "CommentCount": "number", "LastCalculated": "datetime",
    },
    "Courier Companies": {"Title": "text", "CourierCode": "text", "Depot": "multichoice", "Active": "bool"},
    "DSV App Settings": {
        "Title": "text", "RefreshEnabled": "bool", "RefreshMinutes": "number", "QualityMinReplies": "number",
        "QualityThreshold": "number", "BonusMinReplies": "number", "BonusThreshold": "number",
        "BonusAmount": "number",
    },
    "DSV Report Requests": {
        "Title": "text", "ReportKind": "choice", "SenderName": "text", "CourierCode": "text",
        "DepotName": "text", "MonthStart": "date", "RequestStatus": "choice", "ReportUrl": "text",
        "RequestMessage": "text",
    },
}
# Mismatches the app tolerates (it still works) but that lose information.
SOFT = {("Survey Responses", "ReceivedDate", "date"):
        "Date only: the time the SMS arrived is not stored. Change the column to 'Date and time'."}


def kind(p):
    t, f = p.get("type"), p.get("format", "")
    if t == "object" and "Value" in (p.get("properties") or {}):
        return "choice"
    if t == "array" and "Value" in ((p.get("items") or {}).get("properties") or {}):
        return "multichoice"
    if t == "string":
        return {"date": "date", "date-time": "datetime"}.get(f, "text")
    if t in ("number", "integer"):
        return "number"
    if t == "boolean":
        return "bool"
    return t or "?"


def main(path):
    z = zipfile.ZipFile(path)
    name = next(n for n in z.namelist() if n.replace("\\", "/") == "References/DataSources.json")
    sources = {d["Name"]: d for d in json.loads(z.read(name))["DataSources"]}
    errors = warnings = 0
    for lst, cols in EXPECTED.items():
        d = sources.get(lst)
        if not d:
            print(f"ERROR  {lst}: data source missing from the app"); errors += 1; continue
        md = json.loads(next(iter(d["DataEntityMetadataJson"].values())))
        props = md["schema"]["items"]["properties"]
        actual = {p.get("title", k): (k, kind(p)) for k, p in props.items()}
        for col, want in cols.items():
            if col not in actual:
                print(f"ERROR  {lst}.{col}: column missing"); errors += 1; continue
            internal, got = actual[col]
            if got == want:
                continue
            soft = SOFT.get((lst, col, got))
            if soft:
                print(f"WARN   {lst}.{col}: {got} (expected {want}). {soft}"); warnings += 1
            else:
                print(f"ERROR  {lst}.{col}: is {got}, formulas expect {want} (internal name {internal})"); errors += 1
        print(f"OK     {lst}: {len(cols)} columns checked")
    print(f"RESULT: {'PASS' if not errors else 'FAIL'} ({errors} errors, {warnings} warnings)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
