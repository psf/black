async def main():
    first_result, second_result = await (client.fetch_the_first_and_second_results_from_the_server)
    first_result, second_result = (await (client.fetch_first_and_second_results_from_the_server(arg)))
    results[0], second_result = await (client.fetch_the_first_and_second_results_from_the_server_now)
    # Already exploded inside the nested target, so it stays that way
    (
        first_result_from_the_server,
        second_result_from_the_server,
    ), third_result = await (client.fetch_the_first_second_and_third_results_from_the_server)
    # `await (` is one column too long
    first_result_from_the_server, second_result_from_the_server, results["xxx"] = await (client.fetch_results(arg))


# output


async def main():
    first_result, second_result = await (
        client.fetch_the_first_and_second_results_from_the_server
    )
    first_result, second_result = await (
        client.fetch_first_and_second_results_from_the_server(arg)
    )
    results[0], second_result = await (
        client.fetch_the_first_and_second_results_from_the_server_now
    )
    # Already exploded inside the nested target, so it stays that way
    (
        first_result_from_the_server,
        second_result_from_the_server,
    ), third_result = await (
        client.fetch_the_first_second_and_third_results_from_the_server
    )
    # `await (` is one column too long
    first_result_from_the_server, second_result_from_the_server, results["xxx"] = (
        await client.fetch_results(arg)
    )
