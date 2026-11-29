/**
 * auth.js — Cognito authentication helpers
 *
 * WHAT IT DOES:
 *   - login(email, password)  → authenticates against Cognito User Pool
 *   - logout()                → signs out current user
 *   - getSession()            → returns active Cognito session (or rejects)
 *   - getIdToken()            → extracts JWT ID token for API auth headers
 *
 * FLOW:
 *   App mount → getSession() → if valid, user is authed
 *   Login form → login() → on success, app re-renders as authed
 *   API calls → getIdToken() → JWT sent as Bearer token
 *
 * HANDLES:
 *   - newPasswordRequired challenge (first login after admin-created user)
 *   - Session refresh (Cognito SDK handles token rotation)
 */
import { CognitoUserPool, CognitoUser, AuthenticationDetails } from 'amazon-cognito-identity-js';
import config from './config';

const userPool = new CognitoUserPool({
  UserPoolId: config.cognito.userPoolId,
  ClientId: config.cognito.userPoolClientId,
});

export function login(email, password) {
  return new Promise((resolve, reject) => {
    const user = new CognitoUser({ Username: email, Pool: userPool });
    const authDetails = new AuthenticationDetails({ Username: email, Password: password });
    user.authenticateUser(authDetails, {
      onSuccess: (session) => resolve(session),
      onFailure: (err) => reject(err),
      newPasswordRequired: (userAttributes) => {
        delete userAttributes.email_verified;
        delete userAttributes.email;
        user.completeNewPasswordChallenge(password, userAttributes, {
          onSuccess: (session) => resolve(session),
          onFailure: (err) => reject(err),
        });
      },
    });
  });
}

export function logout() {
  const user = userPool.getCurrentUser();
  if (user) user.signOut();
}

export function getSession() {
  return new Promise((resolve, reject) => {
    const user = userPool.getCurrentUser();
    if (!user) return reject(new Error('No user'));
    user.getSession((err, session) => {
      if (err) return reject(err);
      resolve(session);
    });
  });
}

export function getIdToken() {
  return getSession().then(s => s.getIdToken().getJwtToken());
}
