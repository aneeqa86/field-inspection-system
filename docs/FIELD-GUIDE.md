# Field guide

For field crews using the Field Inspection System. **Demo data:** the network is synthetic (Al Malqa, Riyadh, generated for App 2).

You need: an ArcGIS account in the *Field Inspection Crew* group, and the **ArcGIS Field Maps**, **ArcGIS Survey123** and **ArcGIS QuickCapture** apps on your phone. Sign in to each app once with the same account.

## 1. Find the work (Field Maps)

1. Open **Field Inspection Map (crew)** in Field Maps.
2. Asset colours:

   | Colour | Meaning |
   |---|---|
   | Dark red | Overdue **and** high or critical risk: go here first |
   | Orange | High or critical risk |
   | Purple | Inspection overdue (pipes every 5 years, valves 2, hydrants 1; illustrative intervals) |
   | Green | Up to date |

3. Search by asset ID (`VALV-000123`), or use a pressure-zone bookmark.
4. Tap an asset. The pop-up shows when it was last inspected and how many days it is overdue.

## 2. Inspect (Survey123)

1. In the asset's pop-up tap **Inspect in Survey123**. The form opens with the asset ID filled in, and returns to Field Maps when you submit. (Without the field app, use **Open the form in a browser**.)
2. The form looks the asset up and fills material or type, diameter, install year, zone, asset age, days since the last inspection, and whether it is overdue. If it says *not found* and you are offline, carry on; the lookup needs a connection.
   You can also start from the form: scan the asset tag, type the ID, or use **Find an asset** (pick type and zone, then the asset).
3. Choose the visit type, capture the location (wait for accuracy better than 15 m; the form warns you otherwise), and rate the overall condition 1 (very good) to 5 (very poor).
4. Add one **defect** per problem: component, then defect type (the list depends on the component), then severity (the list depends on the defect), an optional photo and a note. The defect location defaults to where you stand.
5. The form shows the **condition score** and **result**. A failed inspection, or any high or critical defect, raises a work order automatically within a few minutes, and the supervisor is notified.
6. Follow-up: answer *Follow-up visit needed?* (pre-set to Yes for failures) and the due date (pre-set from the priority).
7. Optional: sign, and ask for a PDF **certificate** (passed inspections only; certificates cost ArcGIS credits and are limited per day).
8. Submit. The thank-you screen explains what happens next.

### Follow-ups (Inbox)

Survey123 > the inspection form > **Inbox** lists inspections with an open follow-up. Open one, update it, set **Follow-up status** to **Done**, and submit. You can also close follow-ups in Field Maps: tap the inspection point, Edit.

### Languages

Survey123 > the form > menu > Language: English, Arabic or Urdu. Arabic and Urdu are machine-drafted and under review.

## 3. Quick reports (QuickCapture)

For problems you spot on the way: open **Field Inspection Quick Reports** and tap a button: **Leak**, **Damaged hydrant**, **Stuck valve**, **Illegal connection** or **Other issue**. One tap saves a point with the time, your user name and a default severity. Add a photo if useful (optional, kept small). **Full inspection** opens the Survey123 form and brings you back to QuickCapture afterwards. In Field Maps, quick reports fill in the nearest valve or hydrant ID within 30 m.

## 4. Working offline

- **Field Maps:** download the map for your district (map > Download, or an area your administrator prepared). Edits sync when you are back online. *Prepared offline areas need App 2's layer to be sync-enabled first (see docs/SCHEMA-REQUESTS.md, R1); until then, Field Maps cannot take this map offline.*
- **Survey123:** the form works offline; submissions wait in the Outbox and send when you reconnect. Asset lookups and the *Find an asset* list need a connection.
- **QuickCapture:** works offline; reports send when you reconnect.

## 5. After an update

When the form changes, the Survey123 field app shows *update available*: accept it before your next inspection.

---

## QuickCapture designer step

*For the administrator, once per org.* `scripts/build_quickcapture.py` creates the project and its five report buttons. The **Full inspection** button is added in the designer because its JSON is not documented:

1. Open https://quickcapture.arcgis.com and sign in; open **Field Inspection Quick Reports**.
2. If the designer reports a problem with the project, note the message and tell the developer (the project JSON was written by script and has not been opened in the designer yet).
3. Add a button > **Link** > **Survey123 field app**. Choose the survey **Water asset inspection**. Turn on **return to QuickCapture after submitting the survey**. Label: *Full inspection*.
4. Save. The URL it builds should match the one `build_quickcapture.py` prints (`arcgis-survey123://?itemID=<crew form>&callback=https://quickcapture.arcgis.app`).

## Field Maps settings not in the web map JSON

`scripts/build_fieldmaps.py` writes the layers, symbology, pop-ups, smart forms (visibility, required, editable and calculated expressions), bookmarks and offline settings. Check once in **Field Maps Designer** (https://fieldmaps.arcgis.com) that the forms appear as expected, and set any app-only options you want (for example location sharing, which is off).
