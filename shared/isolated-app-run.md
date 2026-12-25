# Run an app away from its real accounts

For checking an app that can reach the user's real accounts or data from this machine, through
signed-in CLIs, a keychain or a folder in the home directory. A separate port and data folder
are not enough: the app still finds the logins. Used by `/levelup`.

Build first, because the sandbox blocks the build tools. Then, in a new temporary directory:

1. **Stub the CLIs.** Put a script in `bin/` for each one the app calls (`gh`, `glab`, `claude`, ...).
   It appends its name and arguments to a log and exits 1.
2. **Seed invented data** in the app's own file or database format, in a temporary data folder.
   Include a long title, markup in a text, and an empty and a failed source.
3. **Write a sandbox profile** (macOS) that allows only this app to run and blocks the internet,
   the real data and the keychain. Use resolved paths (`pwd -P`), or the rules do not match:

   ```
   (version 1)
   (allow default)
   (deny process-exec*)
   (allow process-exec* (subpath "<temp dir>") (literal "/bin/sh") (literal "/bin/bash")
     (literal "/usr/bin/curl"))
   (deny network-outbound (remote ip))
   (allow network-outbound (remote ip "localhost:<port>"))
   (deny file-read* file-write* (subpath "<home>/.<app>") (subpath "<home>/.config")
     (subpath "<home>/.claude") (subpath "<home>/Library/Keychains"))
   (deny mach-lookup (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd")
     (global-name "com.apple.securityd.xpc"))
   ```

4. **Prove the block before starting the app.** Inside the sandbox, a stub runs, and the real CLI by
   its full path, a request to the internet and a read of the real data folder all fail.
   Make the request with `/usr/bin/curl`, which the profile allows for this: exit 7 is a blocked
   connection, while 126 or 137 means `curl` never ran and proves nothing. macOS kills a copied
   system binary.
5. **Start it with an empty environment:** `env -i HOME=<temp>/home PATH=<temp>/bin:/usr/bin:/bin <the
   app's own settings> sandbox-exec -f <profile> <binary>`. An app that asks the login shell for
   its `PATH` also needs `SHELL` set to a stub that prints this one.
6. **Afterwards**, read the stub log for calls you did not expect, stop the app and remove the
   directory.

List what this leaves unchecked: every flow that needs a real account.
