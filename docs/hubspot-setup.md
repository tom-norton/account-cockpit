# HubSpot setup guide

This connects the Cockpit's **Live HubSpot** mode to a HubSpot portal. You create one API key, check it, then let a script create the properties and demo companies for you. No property is created by hand.

Budget 15 minutes. Use a sandbox or test portal, never one holding real customer data.

You don't need any of this to run the demo. Without a key the app uses its built-in demo data.

---

## 1. Before you start

- You need to be a **super admin** in the HubSpot portal, or have the **Developer tools access** permission.
- Have the repo set up locally (see the README's "Run it locally"), so you can run the scripts in steps 4–5.

---

## 2. Why a service key and not a private app

HubSpot stopped letting existing accounts create new **legacy private apps** on 26 October 2026. Existing ones keep working, but new integrations use **service keys**. A service key works the same way for this app: a token, sent with every request, limited to the scopes you tick.

---

## 3. Create the service key

1. In HubSpot, click **Development** in the main navigation.
   (Some portals show it under the **settings gear** → **Integrations** → **Service Keys** instead. Either path leads to the same page.)
2. In the left sidebar, click **Keys**, then **Service keys**.
3. Click **Create service key** (top right).
4. **Name:** `Account Cockpit`.
5. Click **Add new scope**. A panel opens on the right with a search box (**Find a scope**). Search for and tick each of these:

   | Search for | Tick | Why the app needs it |
   |---|---|---|
   | `companies` | `crm.objects.companies.read`, `crm.objects.companies.write` | Read the accounts, create the demo companies |
   | `schemas.companies` | `crm.schemas.companies.read`, `crm.schemas.companies.write` | Create the eight `cockpit_*` company properties |
   | `contacts` | `crm.objects.contacts.read`, `crm.objects.contacts.write` | Read and create tasks (see below) |
   | `owners` | `crm.objects.owners.read` | Assign the task to you (optional, but nice) |

   That's seven scopes in total. There is no "tasks" scope: searching for it finds nothing. HubSpot treats tasks as engagements, like notes and calls, and they use the contacts scopes. `contacts.write` also allows editing contacts, which is broader than this app needs. The app never reads or changes contacts.

6. Click **Update**, then **Create** (top right), then confirm in the dialog.
7. Copy the key (it starts with `pat-`). You can come back to the key's page to view or rotate it later.

---

## 4. Add the key and check it

1. In the repo folder, copy `.env.example` to a new file called `.env`. `.env` is git-ignored, so it is never committed.
2. Paste the key after `HUBSPOT_TOKEN=`, with no quotes or spaces:

   ```
   HUBSPOT_TOKEN=pat-eu1-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
   ```

3. Run the read-only check:

   ```
   .venv\Scripts\python scripts\check_hubspot.py
   ```

   Every line should say **PASS**. A **FAIL** line tells you which scope to add. Go back to the key's page, click **Edit**, add the scope and save, then run the check again.

---

## 5. Seed the demo companies

```
.venv\Scripts\python scripts\seed_hubspot.py
```

This creates a property group called **Account Cockpit** with eight company properties (ARR, segment, seats, renewal date, customer since, CSM sentiment and note, last CSM touch), plus one tag property, `cockpit_demo_record`, that marks everything the script created. It then creates 24 fictional companies. Their domains end in `.example`, a reserved domain that can never belong to a real company, so HubSpot won't try to enrich them.

It is safe to re-run. Companies are matched on domain and updated, not duplicated, and the dates are refreshed relative to today.

Check it worked: **CRM → Companies** should list Halvorsen Freight, Kestrel Capital and the rest. Open one, and the **Account Cockpit** property group is in the record's sidebar.

---

## 6. Run the app in live mode

```
.venv\Scripts\streamlit run app.py
```

With `HUBSPOT_TOKEN` set, the sidebar's **Data source** defaults to **Live HubSpot**. Pick an account, edit the draft if you want, and click **Approve and create task**. In HubSpot, open that company. The task is on its timeline and in **CRM → Tasks**, assigned to you and due on the date shown.

If anything goes wrong, the app falls back to demo data and says why in the sidebar. It never shows a stack trace.

---

## 7. Clean up

```
.venv\Scripts\python scripts\reset_hubspot.py          # shows what it would remove
.venv\Scripts\python scripts\reset_hubspot.py --yes    # removes it
```

This removes every company tagged `cockpit_demo_record` and the tasks associated with them, and nothing else. Removed records sit in HubSpot's recycle bin for 90 days. The property definitions stay, because they are harmless and re-seeding needs them.

---

## What the app does and doesn't touch

| | Reads | Writes |
|---|---|---|
| Companies | Only those tagged `cockpit_demo_record` | Only the seed and reset scripts, never the app |
| Tasks | — | One per approved step, only when you click Approve |
| Anything else | Owners (to assign the task) | Nothing |

Product usage and support tickets are **not** read from HubSpot. They come from mock CSVs in `data/`, joined to the companies on domain. See the README for why.
