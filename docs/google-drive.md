# Connect a Google Drive folder

The bot reads one Drive folder every hour. Edit a document there and the bot answers from the new
version. It can only read, and it only sees the folder you share with it.

It reads Google Docs, PDF, Word and HTML files placed directly in the folder, not in subfolders.
Everything in the folder becomes part of the demo that visitors can read, so put nothing private in it.

Menu names below can differ a little, because Google moves them around.

## 1. Create the robot user (about 5 minutes)

1. Open <https://console.cloud.google.com/projectcreate>, name the project `support-bot`, press **Create**,
   and pick that project at the top of the page. This needs no payment card. If Google says you have reached
   your project limit, use a project you already have: the robot user gets no rights in it.
2. Open <https://console.cloud.google.com/flows/enableapi?apiid=drive.googleapis.com> and enable the
   **Google Drive API** for that project.
3. Open <https://console.cloud.google.com/iam-admin/serviceaccounts>, press **Create service account**,
   name it `support-bot-reader`, then press **Create and close**. It needs no roles.
4. Click the new account, then **Keys**, **Add key**, **Create new key**, **JSON**, **Create**. A file is
   downloaded. It works like a password: never send it in a chat or put it in this project's folder.
5. Copy the account's email address. It ends in `.iam.gserviceaccount.com`.

If Google says that creating keys is turned off, the account belongs to an organisation with that rule.
Use a personal Google account, or ask its administrator.

## 2. Create and share the folder (about 2 minutes)

1. In Google Drive, make a folder, for example `Shop documents`.
2. Upload `demo/files/warranty-and-repairs.docx`, open it, and choose **File, Save as Google Docs**. Name
   the new document exactly `Warranty and Repairs` and delete the uploaded Word file from the folder.
3. Right-click the folder, **Share**, paste the robot user's email address, choose **Viewer** (Drive
   suggests Editor), untick **Notify people**, and share.
   Leave "General access" on **Restricted**.
4. Open the folder. The last part of its web address, after `/folders/`, is the folder's ID.

## 3. Tell the bot

Move the key file out of the downloads folder and make it readable only for you:

```bash
mkdir -p ~/.config/support-bot
mv ~/Downloads/the-downloaded-file.json ~/.config/support-bot/drive-key.json
chmod 600 ~/.config/support-bot/drive-key.json
```

Then add two lines to `.env`:

```
GOOGLE_DRIVE_KEY=~/.config/support-bot/drive-key.json
GOOGLE_DRIVE_FOLDER=the folder's ID
```

Run `make sync`. It prints what changed, or which files it skipped and why.
Google reports an edit up to about two minutes late, so wait a moment before you sync by hand.
The live service gets the same two settings, with the content of the key file instead of its path.

## What happens when something goes wrong

| What | The bot |
|---|---|
| Drive doesn't answer, or the folder is no longer shared | keeps the documents it has and tries again in an hour |
| A file is removed from the folder | removes that document |
| A file can't be read, or is larger than 4 MB | keeps the version it has and reports the file |
| A file has the same title as another document | leaves it out and reports it |

Visitors who already have their own copy of the shop keep the documents they started with.
