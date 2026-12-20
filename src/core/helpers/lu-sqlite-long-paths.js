"use strict";

// The upstream updater still passes ordinary Windows paths to node:sqlite.
// SQLite also needs room for -journal, -wal and -shm beside the database.
if (process.platform === "win32") {
    const path = require("node:path");
    const sqlite = require("node:sqlite");
    const DatabaseSync = sqlite.DatabaseSync;
    const drivePath = /^[a-z]:[\\/]/i;
    const vacuumInto = /^(\s*VACUUM\s+INTO\s+')((?:[^']|'')*)('\s*;?\s*)$/i;

    function extendedDatabasePath(file) {
        if (typeof file !== "string" || file.length < 240 || !drivePath.test(file)) {
            return file;
        }
        return path.toNamespacedPath(file);
    }

    sqlite.DatabaseSync = new Proxy(DatabaseSync, {
        construct(target, args, newTarget) {
            if (args.length > 0) {
                args[0] = extendedDatabasePath(args[0]);
            }
            return Reflect.construct(target, args, newTarget);
        },
    });

    // The shipped updater uses standalone VACUUM INTO with a quoted filename.
    // Adapt just that statement. SQLite does not inherit the source filename's
    // extended-path handling when it opens the destination.
    const exec = DatabaseSync.prototype.exec;
    DatabaseSync.prototype.exec = function (statement) {
        if (typeof statement === "string") {
            statement = statement.replace(vacuumInto, (_, prefix, filename, suffix) => {
                const file = extendedDatabasePath(filename.replaceAll("''", "'"));
                return prefix + file.replaceAll("'", "''") + suffix;
            });
        }
        return exec.call(this, statement);
    };
}
