// ESLint security scan for client scripts (run by .github/workflows/security.yml).
// Kept separate from .eslintrc, which drives general linting via pre-commit.
// Rules at "error" block merges; "warn" rules are reported for review.
// See SECURITY_TOOLING.md.
import security from "eslint-plugin-security";

export default [
	{
		ignores: ["**/node_modules/**", "jalipartners/public/dist/**", "jalipartners/public/js/lib/**"],
	},
	{
		files: ["jalipartners/**/*.js"],
		languageOptions: {
			ecmaVersion: 2022,
			sourceType: "script",
		},
		linterOptions: {
			reportUnusedDisableDirectives: "error",
		},
		plugins: { security },
		rules: {
			// High: code execution / injection sinks
			"no-eval": "error",
			"no-implied-eval": "error",
			"no-new-func": "error",
			"no-script-url": "error",
			"security/detect-eval-with-expression": "error",
			"security/detect-non-literal-require": "error",
			"security/detect-unsafe-regex": "error",
			"security/detect-bidi-characters": "error",
			"security/detect-disable-mustache-escape": "error",
			"security/detect-pseudoRandomBytes": "error",
			"security/detect-buffer-noassert": "error",
			"security/detect-new-buffer": "error",
			// Medium: review when reported
			"security/detect-non-literal-regexp": "warn",
			"security/detect-possible-timing-attacks": "warn",
			"security/detect-child-process": "warn",
			"security/detect-non-literal-fs-filename": "warn",
			// Mostly noise on Frappe form code (frm.doc[fieldname] everywhere)
			"security/detect-object-injection": "off",
		},
	},
];
