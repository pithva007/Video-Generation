import { NextRequest, NextResponse } from "next/server";
import crypto from "crypto";

// Appends waitlist signups to a Google Sheet using a service account.
// No SDK dependency: we mint the OAuth2 access token ourselves (RS256 JWT
// signed with Node's crypto) and call the Sheets REST API directly.
//
// Required env (see frontend/.env.example):
//   GOOGLE_SHEETS_CLIENT_EMAIL  service account email
//   GOOGLE_SHEETS_PRIVATE_KEY   service account private key (\n-escaped)
//   WAITLIST_SPREADSHEET_ID     the ID from the sheet's URL
//   WAITLIST_SHEET_NAME         optional tab name, defaults to Sheet1

const b64url = (input: Buffer | string): string =>
  (typeof input === "string" ? Buffer.from(input) : input)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");

async function getAccessToken(clientEmail: string, privateKey: string): Promise<string> {
  const now = Math.floor(Date.now() / 1000);
  const header = b64url(JSON.stringify({ alg: "RS256", typ: "JWT" }));
  const claims = b64url(
    JSON.stringify({
      iss: clientEmail,
      scope: "https://www.googleapis.com/auth/spreadsheets",
      aud: "https://oauth2.googleapis.com/token",
      iat: now,
      exp: now + 3600,
    })
  );
  const signingInput = `${header}.${claims}`;
  const signature = crypto.createSign("RSA-SHA256").update(signingInput).sign(privateKey);
  const jwt = `${signingInput}.${b64url(signature)}`;

  const res = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer",
      assertion: jwt,
    }),
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`Google token exchange failed (${res.status}): ${await res.text()}`);
  }
  const data = await res.json();
  return data.access_token;
}

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();

    // Honeypot: real users never fill this hidden field. Report success (not an
    // error) so a bot can't tell it was filtered. The field is named "hp" here
    // and rendered with a non-autofill name on the client so genuine visitors —
    // including those with password managers/autofill — never trip it.
    //
    // We deliberately do NOT treat a filled "company" as a bot signal: browsers
    // autofill a field named "company", so the old honeypot silently dropped
    // real signups. Any lingering client that still sends "company" is written
    // normally; only the non-autofill "hp" field filters bots.
    if (body.hp) {
      return NextResponse.json({ success: true });
    }

    const name = String(body.name || "").trim();
    const phone = String(body.phone || "").trim();
    const email = String(body.email || "").trim();

    if (name.length < 2 || name.length > 100) {
      return NextResponse.json({ error: "Please enter your name." }, { status: 400 });
    }
    if (!/^[+().\-\s\d]{7,25}$/.test(phone)) {
      return NextResponse.json({ error: "Please enter a valid phone number." }, { status: 400 });
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email) || email.length > 200) {
      return NextResponse.json({ error: "Please enter a valid email address." }, { status: 400 });
    }

    const clientEmail = process.env.GOOGLE_SHEETS_CLIENT_EMAIL;
    const privateKey = (process.env.GOOGLE_SHEETS_PRIVATE_KEY || "").replace(/\\n/g, "\n");
    const spreadsheetId = process.env.WAITLIST_SPREADSHEET_ID;
    const sheetName = process.env.WAITLIST_SHEET_NAME || "Sheet1";

    if (!clientEmail || !privateKey || !spreadsheetId) {
      return NextResponse.json(
        { error: "The waitlist is not configured yet. Please try again later." },
        { status: 503 }
      );
    }

    const token = await getAccessToken(clientEmail, privateKey);

    const range = encodeURIComponent(`${sheetName}!A:D`);
    const appendRes = await fetch(
      // RAW (not USER_ENTERED) so values are stored verbatim — otherwise Sheets
      // interprets a phone like "+9198..." as a formula/number and drops the
      // leading "+" (and any leading zeros).
      `https://sheets.googleapis.com/v4/spreadsheets/${spreadsheetId}/values/${range}:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          values: [[new Date().toISOString(), name, phone, email]],
        }),
        cache: "no-store",
      }
    );

    if (!appendRes.ok) {
      const detail = await appendRes.text();
      if (appendRes.status === 403) {
        // Valid credentials but the spreadsheet ACL rejects the caller:
        // the sheet hasn't been shared with the service account.
        console.error(
          `Sheets append 403 — share the spreadsheet with ${clientEmail} as Editor. Detail: ${detail}`
        );
      } else if (appendRes.status === 404) {
        console.error(
          `Sheets append 404 — WAITLIST_SPREADSHEET_ID or WAITLIST_SHEET_NAME ("${sheetName}") is wrong. Detail: ${detail}`
        );
      } else {
        console.error(`Sheets append failed (${appendRes.status}): ${detail}`);
      }
      return NextResponse.json(
        { error: "Could not save your signup right now. Please try again." },
        { status: 502 }
      );
    }

    // updatedRange looks like "Sheet1!A42:D42" — row 42 minus the header
    // row gives the signup's position on the list.
    const appendData = await appendRes.json();
    let position: number | null = null;
    const match = /![A-Z]+(\d+)/.exec(appendData?.updates?.updatedRange || "");
    if (match) {
      position = Math.max(1, parseInt(match[1], 10) - 1);
    }

    return NextResponse.json({ success: true, position });
  } catch (error: any) {
    console.error(`Waitlist signup failed: ${error?.message || error}`);
    return NextResponse.json(
      { error: "Could not save your signup right now. Please try again." },
      { status: 500 }
    );
  }
}
