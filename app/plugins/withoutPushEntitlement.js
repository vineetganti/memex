// Removes the push-notification entitlement (aps-environment) that expo-notifications adds to the iOS project. Memex
// sends only local notifications (src/lib/notify.ts), which need no entitlement, and Xcode's free Personal Team cannot
// sign an app that has one ("Personal development teams do not support the Push Notifications capability").
// Listed before expo-notifications in app.config.ts (entitlement mods run in reverse order); runs at `npx expo prebuild`.
const { withEntitlementsPlist } = require("expo/config-plugins");

module.exports = function withoutPushEntitlement(config) {
  return withEntitlementsPlist(config, (c) => {
    delete c.modResults["aps-environment"];
    return c;
  });
};
