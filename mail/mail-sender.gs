// Script-AI mail sender: a Google Apps Script web app that emails from the owner's Gmail (100 recipients a day).
// Setup: mail/README.md. The secret is stored in Project Settings > Script Properties, never in this file.
function doPost(e) {
  let ok = false;
  try {
    const secret = PropertiesService.getScriptProperties().getProperty('MAIL_SECRET');
    const mail = JSON.parse(e.postData.contents);
    if (secret && mail.secret === secret) {
      MailApp.sendEmail({ to: mail.to, subject: mail.subject, body: mail.text, htmlBody: mail.html, name: 'Script-AI' });
      ok = true;
    }
  } catch (err) {
    console.error(err.message); // shown under Executions; the caller only learns that it failed
  }
  return ContentService.createTextOutput(JSON.stringify({ ok })).setMimeType(ContentService.MimeType.JSON);
}
