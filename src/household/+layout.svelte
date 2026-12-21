<script lang="ts">
  import Layout from '../routes/+layout.svelte';
  let {children} = $props();
</script>
<Layout>{@render children()}</Layout>
