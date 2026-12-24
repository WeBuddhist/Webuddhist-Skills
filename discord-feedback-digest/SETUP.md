# Discord Feedback Digest deployment

Use the existing private host and manual workflow. Do not run the legacy writer.
Deploy scripts to scripts/, keep the existing .discord-feedback-state.json seed and
install digest-prompt.md at 80_SYSTEM/82_Skills/UX/discord-feedback-digest/.
Run python scripts/test_feedback.py with the workflow dependencies before rollout.

1. Verify the [Feedback folder](https://drive.google.com/drive/folders/1Vk1yDZMBgmlnYmi4Bmm1om1sE79iWhFn)
   under 21 WeBuddhist App. Require limited access and an approved individual reader list.
   Never broaden visibility. Confirm both configured channels are approved exclusively for
   general app processing, including screenshots, model processing and retention. Stop on
   mixed scopes. Refer partner material privately through the Drive playbook.
2. Restrict the feedback-drive environment to main and approved reviewers. Bind
   FEEDBACK_WIF_PROVIDER and FEEDBACK_SERVICE_ACCOUNT to this repository and environment
   using GitHub OIDC. Enable Drive and Docs APIs. Use a dedicated principal granted only
   the required folder access. The Drive scope permits listing pre-existing files and ACLs.
   Set FEEDBACK_READERS as a secret of space-separated approved email addresses including
   the service account. Reuse DISCORD_BOT_TOKEN and WEBUDDHIST_FEEDBACK_DIGEST.
3. Run test, then pilot twice. Verify one synthetic document, one inline image and a clickable
   synthetic reference. Confirm no repository changes. After pair sign-off set
   FEEDBACK_PILOT_VERIFIED=true and FEEDBACK_APPROVAL=mother-only-retention-kimi-approved.
4. Inventory legacy files with python scripts/inventory_feedback.py in a hydrated checkout.
   Use publish with full_history_channel for each approved channel separately. Reconcile
   surviving messages against historical reports, screenshot IDs and missing/deleted sources
   in restricted review. Never infer missing references or blindly import Markdown. Keep
   originals intact. Replay is keyed by Discord channel and message, images by content hash.
5. Use blank inputs for incremental publication. Hours and full history never change the
   cursor. Verified native Docs carry source keys and incremental cursors in Drive properties.
   Keep these Docs in place. If publication is interrupted, inspect a partial document before
   retrying. A missing image, invalid reference or ACL mismatch stops collection. Repair
   the affected document or access first. Never reset the seed or re-run an old workflow.
   For rollback pause dispatch and retain Drive documents. Do not resume vault output.
