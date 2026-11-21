# YouTube library setup

Library mode saves an unlisted playlist in your YouTube account. It uses your own Google Cloud project so your runs do not share someone else's API quota.

1. Open the [Google Cloud console](https://console.cloud.google.com/) and create a project for Music Roulette.
2. In **APIs & Services**, open **Library**, find **YouTube Data API v3**, and enable it for the project.
3. Open **OAuth consent screen** and configure the audience as **External**. Add your email as a contact and complete the required app fields.
4. Publish the OAuth app to **Production before signing in**. A consent screen left in Testing issues a sign-in that expires after seven days, so scheduled playlists will stop working even though the initial setup succeeds.
5. Open **Credentials**, choose **Create credentials**, choose **OAuth client ID**, and select **Desktop app**. Keep the client ID and client secret available for the setup command.
6. Install the library dependencies if needed, then start setup:

   ```sh
   uv tool install 'music-roulette[library]'
   roulette init --mode library
   ```

7. Follow the printed sign-in steps. When asked, enter the desktop OAuth client ID and client secret, open the authorization URL, and approve access with the YouTube account that should own the playlists.
8. Run the check again:

   ```sh
   roulette doctor
   ```

`doctor` confirms that YouTube authorization works. If it warns that `refresh_token_expires_in` is present or that the app is still in Testing, return to the consent screen, publish the app to Production, and run setup again.
