<?php
/**
 * Plugin Name: Bookmarked Laws HTML Preview
 * Description: Full-page Swiss-editorial HTML reader & bookmark preview for Indonesian legislation via [bookmarked_law_preview id="..."] shortcode.
 * Version: 1.2.12
 * Author: Julianda Rosyadi
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Render full-page HTML viewer directly when a page uses [bookmarked_law_preview].
 * Avoids narrow theme container constraints and ensures native sticky header & TOC behavior.
 */
function iiijul_bookmarked_law_fullpage_render() {
	if ( ! is_singular( 'page' ) ) {
		return;
	}

	global $post;
	if ( ! $post || ! has_shortcode( $post->post_content, 'bookmarked_law_preview' ) ) {
		return;
	}

	if ( ! preg_match( '/\[bookmarked_law_preview[^\]]*id=["\']([^"\']+)["\']/', $post->post_content, $m ) ) {
		return;
	}

	$doc_id   = sanitize_title( $m[1] );
	$viewer   = plugin_dir_path( __FILE__ ) . 'viewer/index.html';
	if ( ! file_exists( $viewer ) ) {
		return;
	}

	$html = file_get_contents( $viewer );
	if ( false === $html ) {
		return;
	}

	$config = array(
		'doc'     => $doc_id,
		'dataUrl' => plugins_url( 'data/' . rawurlencode( $doc_id ) . '.json?v=1.2.12', __FILE__ ),
		'backUrl' => home_url( '/bookmarked-laws/' ),
	);

	$inject = '<script>window.__BLV_CONFIG__ = ' . wp_json_encode( $config ) . ';</script>';
	$html   = str_replace( '</head>', $inject . "\n</head>", $html );

	status_header( 200 );
	header( 'Content-Type: text/html; charset=utf-8' );
	echo $html; // phpcs:ignore WordPress.Security.EscapeOutput.OutputNotEscaped
	exit;
}
add_action( 'template_redirect', 'iiijul_bookmarked_law_fullpage_render' );

function iiijul_bookmarked_law_preview_shortcode( $atts ) {
	$atts = shortcode_atts(
		array(
			'id' => 'uu-ite-konsolidasi',
		),
		$atts,
		'bookmarked_law_preview'
	);

	$doc_id   = sanitize_title( $atts['id'] );
	$ver      = '1.2.4';
	$src_url  = plugins_url( 'viewer/index.html?doc=' . rawurlencode( $doc_id ) . '&v=' . $ver, __FILE__ );
	$frame_id = 'blv-' . esc_attr( $doc_id );

	ob_start();
	?>
	<div class="iiijul-blv-wrap" style="width:100%;margin:0 auto;">
		<iframe
			id="<?php echo esc_attr( $frame_id ); ?>"
			src="<?php echo esc_url( $src_url ); ?>"
			title="<?php echo esc_attr( 'Pratinjau HTML: ' . $doc_id ); ?>"
			style="width:100%;min-height:820px;border:1px solid rgba(17,17,17,0.10);border-radius:10px;background:#F7F7F5;display:block;"
			loading="lazy"
		></iframe>
	</div>
	<?php
	return ob_get_clean();
}
add_shortcode( 'bookmarked_law_preview', 'iiijul_bookmarked_law_preview_shortcode' );
