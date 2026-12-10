<?php
// PHP-5 compatibility for the unchanged InnoControl application.
if (!function_exists('split')) {
    function split($pattern, $string, $limit = -1) {
        return preg_split('~' . str_replace('~', '\~', $pattern) . '~', (string)$string, $limit);
    }
}
if (!function_exists('ereg')) {
    function ereg($pattern, $string, &$matches = null) {
        $result = preg_match('~' . str_replace('~', '\~', $pattern) . '~', (string)$string, $found);
        $matches = $found;
        return $result ? max(1, strlen($found[0])) : false;
    }
}
if (!function_exists('eregi')) {
    function eregi($pattern, $string, &$matches = null) {
        $result = preg_match('~' . str_replace('~', '\~', $pattern) . '~i', (string)$string, $found);
        $matches = $found;
        return $result ? max(1, strlen($found[0])) : false;
    }
}
if (!function_exists('get_magic_quotes_gpc')) { function get_magic_quotes_gpc() { return false; } }
if (!function_exists('get_magic_quotes_runtime')) { function get_magic_quotes_runtime() { return false; } }
